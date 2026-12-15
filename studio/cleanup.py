"""Schedule cleanup of approved APKs on their capture devices."""

import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import datetime, time as wall_time, timedelta

from . import avd, capture, fusion, workflow as flow
from .common import read, save

LOG = logging.getLogger(__name__)
CARD_OFFSET = 10**15
GROUP_OFFSET = 2 * CARD_OFFSET
APPS_PER_CARD = 12
PACKAGE = re.compile(r"[a-zA-Z]\w*(?:\.[a-zA-Z]\w*)+", re.ASCII)


def init():
    with flow.db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS apk_cleanup (
            id INTEGER PRIMARY KEY, job TEXT NOT NULL UNIQUE, serial TEXT NOT NULL,
            target TEXT NOT NULL, package TEXT NOT NULL, digest TEXT NOT NULL,
            device_id TEXT NOT NULL, installed_path TEXT NOT NULL, due REAL NOT NULL,
            state TEXT NOT NULL, token TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            notified TEXT NOT NULL DEFAULT '', next_at REAL NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0)""")
        conn.execute("CREATE INDEX IF NOT EXISTS apk_cleanup_due ON apk_cleanup(state,next_at,due)")
        conn.execute("""CREATE TABLE IF NOT EXISTS apk_cleanup_notice (
            id INTEGER PRIMARY KEY, signature TEXT NOT NULL UNIQUE, jobs TEXT NOT NULL, anchor TEXT NOT NULL,
            token TEXT NOT NULL, status TEXT NOT NULL DEFAULT '', next_at REAL NOT NULL DEFAULT 0,
            actionable INTEGER NOT NULL, decision TEXT NOT NULL DEFAULT '')""")


def record_install(base, target, serial, device):
    try:
        path = device.installed_base()
        identity = device.adb("shell", "settings", "get", "secure", "android_id", timeout=6).decode().strip()
        if path and re.fullmatch(r"[0-9a-f]{16}", identity) and device.apk_sha:
            save(base / "installed.json", dict(target=target, serial=serial,
                 package=device.package, sha256=device.apk_sha, device_id=identity, installed_path=path))
    except (OSError, ValueError):
        LOG.info("Unable to record installation on %s", serial)


def _discover(*, historical=False):
    with flow.db() as conn:
        jobs = conn.execute("""SELECT j.id,j.project FROM jobs j
            LEFT JOIN apk_cleanup c ON c.job=j.id WHERE j.state='delivered' AND c.id IS NULL""").fetchall()
    for job in jobs:
        base = flow.folder(job)
        install = base / "installed.json"
        if not historical and not install.is_file():
            continue
        try:
            manifest = read(base / "delivery" / "manifest.json")
            build = read(base / "delivery" / "build_attestation.json")
            recorded = read(install) if install.is_file() else {}
            package, digest = build["package"], build["sha256"]
            serial, target = manifest["serial"], manifest.get("device_target", "")
            if manifest["run"] != job["id"] or not serial or not PACKAGE.fullmatch(package):
                continue
            if not re.fullmatch(r"[0-9a-f]{64}", digest) or not build.get("debug"):
                continue
            if recorded:
                if (serial, target, package, digest) != tuple(recorded.get(key) for key in
                        ("serial", "target", "package", "sha256")):
                    continue
            elif not target.startswith("avd:"):
                continue
            approved = datetime.fromisoformat(manifest["approved_at"]).astimezone()
            due = datetime.combine(approved.date() + timedelta(days=1), wall_time(9)).timestamp()
        except (OSError, ValueError, TypeError, KeyError):
            continue
        with flow.db() as conn:
            conn.execute("""INSERT OR IGNORE INTO apk_cleanup
                (job,serial,target,package,digest,device_id,installed_path,due,state,token)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (job["id"], serial, target, package, digest, recorded.get("device_id", ""),
                 recorded.get("installed_path", ""), due, "scheduled" if recorded else "historical",
                 secrets.token_urlsafe(32)))


def _rows(where="", args=()):
    with flow.db() as conn:
        return [dict(row) for row in conn.execute(
            """SELECT c.*,j.name FROM apk_cleanup c JOIN jobs j ON c.job=j.id """ + where, args)]


def _status(row, state, note="", next_at=0, attempts=0):
    with flow.db() as conn:
        conn.execute("UPDATE apk_cleanup SET state=?,note=?,next_at=?,attempts=? WHERE id=? AND state=?",
                     (state, note, next_at, attempts, row["id"], row["state"]))


def _installation(row, connected, live):
    if row["serial"] not in connected:
        return "offline", ""
    if row["target"].startswith("avd:") and live.get(row["target"][4:]) != [row["serial"]]:
        return "changed", ""
    device = capture.Device(row["serial"], {"package": row["package"], "activity": ""})
    if row["device_id"]:
        identity = _android_id(device)
        if identity != row["device_id"]:
            return "changed", ""
    packages = device.adb("shell", "pm", "list", "packages", "--user", "current", row["package"], timeout=10)
    if f"package:{row['package']}".encode() not in packages.splitlines():
        return "absent", ""
    path = device.installed_base()
    if not path or (row["installed_path"] and path != row["installed_path"]):
        return "changed", ""
    digest = device.adb("shell", "sha256sum", path, timeout=10).decode().split()
    return ("matched", path) if digest and digest[0] == row["digest"] else ("changed", "")


def _resolved_row(row, live):
    if row["target"].startswith("avd:") and row["device_id"]:
        serials = live.get(row["target"][4:], [])
        if len(serials) == 1:
            return {**row, "serial": serials[0]}
    return row


def _connect():
    connected = capture.devices()
    return {d["serial"] for d in connected if d["state"] == "device"}, avd.running(connected)


def _device_state(row, connected, live, known):
    if row["target"].startswith("avd:"):
        name = row["target"][4:]
        serials = live.get(name, [])
        if len(serials) > 1:
            return "conflict"
        if len(serials) == 1 and (row["device_id"] or row["serial"] == serials[0]):
            return "online"
        return "startable" if name in known and row["device_id"] else "offline"
    return "online" if row["serial"] in connected else "offline"


def _availability(row, connected, live, known, identities):
    state = _device_state(row, connected, live, known)
    if state == "online" and row["device_id"]:
        serial = _resolved_row(row, live)["serial"]
        if identities.get(serial) != row["device_id"]:
            return "mismatch"
    return state


def _known_avds():
    try:
        return set(avd.saved_names(avd.executable()))
    except (ValueError, OSError):
        return set()


def _android_id(device):
    identity = device.adb("shell", "settings", "get", "secure", "android_id", timeout=6).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{16}", identity):
        raise ValueError("无法核验设备身份")
    return identity


def _active(row, resolved_serial=None):
    with flow.db() as conn:
        jobs = conn.execute("""SELECT id,project,state FROM jobs WHERE id<>? AND serial<>''
                               AND serial IN (?,?,?) AND state IN ('queued','running','waiting','cancelling','review')""",
                            (row["job"], row["serial"], row["target"], resolved_serial)).fetchall()
    for job in jobs:
        if job["state"] != "review":
            return True
        try:
            if read(flow.folder(job) / "bundle" / "build_attestation.json")["package"] == row["package"]:
                return True
        except (OSError, ValueError, KeyError):
            continue
    return False


def _public(row):
    return {key: row[key] for key in ("id", "job", "name", "serial", "target", "package", "due", "state", "note", "notified")}


def _group_key(row):
    return (row["target"] if row["target"].startswith("avd:") else row["serial"],
            row["device_id"] or row["serial"])


def _group_rows(rows):
    groups = {}
    for row in rows:
        key = _group_key(row)
        groups.setdefault(key, {}).setdefault(row["package"], row)
    return [list(apps.values()) for apps in groups.values()]


def _public_groups(candidates, connected, live, known):
    identities = _device_identities(candidates, live, connected)
    result = []
    for rows in _group_rows(candidates):
        first = rows[0]
        state = _availability(first, connected, live, known, identities)
        serial = _resolved_row(first, live)["serial"]
        result.append({
            "name": (first["target"][4:] if first["target"].startswith("avd:") else first["serial"]),
            "serial": serial,
            "availability": state,
            "apps": [{**_public(row), "can_uninstall": bool(
                state in {"online", "startable"} and row["installed_path"] and row["device_id"]
                and row["state"] in {"scheduled", "pending"}
            )} for row in rows],
        })
    return result


def _device_identities(rows, live, connected):
    result = {}
    for row in rows:
        serial = _resolved_row(row, live)["serial"]
        if serial not in connected or not row["device_id"] or serial in result:
            continue
        try:
            result[serial] = _android_id(capture.Device(serial, {"package": row["package"], "activity": ""}))
        except (ValueError, OSError):
            result[serial] = None
    return result


def dashboard():
    rows = _rows("WHERE c.state IN ('scheduled','pending','approved') ORDER BY c.id DESC")
    try:
        connected, live = _connect()
        groups = _public_groups(rows, connected, live, _known_avds())
    except (ValueError, OSError):
        groups = _public_groups(rows, set(), {}, set())
        for group in groups:
            group["availability"] = "unknown"
    return {"groups": groups, "records": recent()}


def scan():
    _discover(historical=True)
    if not flow.device_lock.acquire(blocking=False):
        raise ValueError("设备正在采集，请在采集完成后重新扫描")
    try:
        connected, live = _connect()
        candidates = []
        seen = set()
        for row in _rows("WHERE c.state IN ('historical','scheduled','pending','kept','blocked') ORDER BY c.due DESC,c.id DESC"):
            key = _group_key(row), row["package"]
            device_row = _resolved_row(row, live)
            if key in seen or _active(row, device_row["serial"]):
                continue
            try:
                status, path = _installation(device_row, connected, live)
            except (ValueError, OSError):
                continue
            if status == "matched":
                try:
                    identity = row["device_id"] or _android_id(capture.Device(
                        device_row["serial"], {"package": row["package"], "activity": ""}))
                except (ValueError, OSError):
                    continue
                seen.add(key)
                with flow.db() as conn:
                    conn.execute("""UPDATE apk_cleanup SET installed_path=?,device_id=? WHERE id=?
                                    AND (installed_path='' OR device_id='')""", (path, identity, row["id"]))
                    if row["state"] == "blocked":
                        conn.execute("UPDATE apk_cleanup SET state='kept',note='' WHERE id=? AND state=?",
                                     (row["id"], row["state"]))
                candidates.append({**_public(row), "serial": device_row["serial"], "can_uninstall": True})
        return candidates
    finally:
        flow.device_lock.release()


def recent():
    return [_public(row) for row in _rows("ORDER BY c.id DESC LIMIT 50")]


def approve(ids):
    ids = list(dict.fromkeys(ids))
    if not ids or len(ids) > 100 or any(not 0 < key < CARD_OFFSET for key in ids):
        raise ValueError("请选择扫描结果中的应用")
    with flow.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = [conn.execute("SELECT state,installed_path,device_id FROM apk_cleanup WHERE id=?", (key,)).fetchone() for key in ids]
        if any(not row or not row["installed_path"] or not row["device_id"] or row["state"] not in
               {"historical", "scheduled", "pending", "kept", "blocked", "approved", "done"} for row in rows):
            raise ValueError("清理记录已变化，请重新扫描")
        for key in ids:
            conn.execute("""UPDATE apk_cleanup SET state='approved', next_at=0, attempts=0, note=''
                          WHERE id=? AND state NOT IN ('approved','done')""", (key,))


def _decide_group(job, key, outcome, token):
    with flow.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        group = conn.execute("SELECT * FROM apk_cleanup_notice WHERE id=? AND anchor=?", (key, job)).fetchone()
        if not group or not hmac.compare_digest(group["token"], token):
            return "denied"
        if not group["actionable"] or group["status"] in {"failed", "superseded"}:
            return "stale"
        if group["decision"]:
            return "applied" if group["decision"] == outcome else "stale"
        ids = json.loads(group["jobs"])
        changed = False
        for app in ids:
            row = conn.execute("SELECT state,installed_path,device_id FROM apk_cleanup WHERE id=?", (app,)).fetchone()
            if row and row["state"] == "pending" and row["installed_path"] and row["device_id"]:
                conn.execute("UPDATE apk_cleanup SET state=?,next_at=0,attempts=0,note='' WHERE id=?", (outcome, app))
                changed = True
            elif row and (row["state"] == outcome or (outcome == "approved" and row["state"] == "done")):
                changed = True
        if changed:
            conn.execute("UPDATE apk_cleanup_notice SET decision=? WHERE id=?", (outcome, key))
    return "applied" if changed else "stale"


def decide(job, event, action, token):
    if not event.isdecimal() or len(event) > 16 or int(event) <= CARD_OFFSET:
        return "denied"
    key = int(event) - CARD_OFFSET
    outcome = {"uninstall": "approved", "keep": "kept"}.get(action)
    if not outcome:
        return "denied"
    if int(event) > GROUP_OFFSET:
        return _decide_group(job, int(event) - GROUP_OFFSET, outcome, token)
    with flow.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT state,token,installed_path FROM apk_cleanup WHERE id=? AND job=?",
                           (key, job)).fetchone()
        if not row or not hmac.compare_digest(row["token"], token):
            return "denied"
        if row["state"] == outcome or (action == "uninstall" and row["state"] == "done"):
            return "applied"
        if row["state"] != "pending" or not row["installed_path"]:
            return "stale"
        conn.execute("UPDATE apk_cleanup SET state=?,next_at=0,attempts=0 WHERE id=?", (outcome, key))
    return "applied"


def _execute(row, connected, live):
    row = _resolved_row(row, live)
    status, _ = _installation(row, connected, live)
    if status == "offline":
        _status(row, "approved", "等待设备重新连接", time.time() + 60, row["attempts"])
    elif status == "absent":
        _status(row, "done", "设备上已无此应用")
    elif status != "matched":
        _status(row, "blocked", "设备或安装包已变化，请重新扫描")
    else:
        device = capture.Device(row["serial"], {"package": row["package"], "activity": ""})
        answer = device.adb("shell", "pm", "uninstall", "--user", "current", row["package"], timeout=30).decode().strip()
        if answer != "Success":
            raise ValueError("ADB 未确认卸载成功")
        if _installation(row, connected, live)[0] != "absent":
            raise ValueError("卸载后回读未通过")
        _status(row, "done", "已卸载并回读确认")


def _device_work():
    rows = _rows("""WHERE (c.state='approved' OR (c.state IN ('scheduled','pending') AND c.due<=?))
                    AND c.next_at<=? ORDER BY c.state='approved' DESC,c.next_at,c.due,c.id LIMIT 50""",
                 (time.time(), time.time()))
    if not rows or not flow.device_lock.acquire(blocking=False):
        return
    try:
        connected, live = _connect()
        known = _known_avds() if any(row["target"].startswith("avd:") for row in rows) else set()
        attempted_start = set()
        for row in rows:
            device_row = _resolved_row(row, live)
            if row["state"] == "approved" and _active(row, device_row["serial"]):
                _status(row, row["state"], "等待设备上的生产任务结束", time.time() + 30, row["attempts"])
                continue
            try:
                if row["state"] == "approved":
                    name = row["target"][4:]
                    if (_device_state(row, connected, live, known) == "startable"
                            and name not in attempted_start):
                        attempted_start.add(name)
                        _status(row, "approved", "正在启动虚拟设备并核对安装包", attempts=row["attempts"])
                        avd.ensure(name)
                        connected, live = _connect()
                        if _active(row, _resolved_row(row, live)["serial"]):
                            continue
                    _execute(row, connected, live)
                    continue
                status, _ = _installation(device_row, connected, live)
                if status == "matched":
                    _status(row, "pending", next_at=time.time() + 180)
                elif status == "offline" and row["installed_path"] and row["device_id"]:
                    _status(row, "pending", "等待设备就绪后核对安装包", time.time() + 60)
                elif status in {"absent", "changed"}:
                    _status(row, "done" if status == "absent" else "blocked",
                            "设备上已无此应用" if status == "absent" else "设备或安装包已变化")
            except (ValueError, OSError):
                attempts = row["attempts"] + 1
                _status(row, "blocked" if attempts >= 3 else row["state"],
                        "ADB 校验或卸载失败，可重新扫描确认", time.time() + 30 * attempts, attempts)
    finally:
        flow.device_lock.release()


def _notify():
    rows = _rows("""WHERE c.state='pending' AND c.due<=? AND c.notified NOT IN ('sent','group:sent')
                 ORDER BY c.due DESC,c.id DESC""", (time.time(),))
    with flow.db() as conn:
        outstanding = [dict(row) for row in conn.execute(
            "SELECT * FROM apk_cleanup_notice WHERE status NOT IN ('sent','failed','superseded') ORDER BY id"
        )]
    if not rows and not outstanding:
        return
    connected, live = _connect()
    known = _known_avds()
    identities = _device_identities(rows, live, connected)

    current = {row["id"]: row for row in rows}
    reserved = set()
    for notice in outstanding:
        ids = json.loads(notice["jobs"])
        rows_in_card = [current[key] for key in ids if key in current]
        if notice["status"] == "queued":
            _send_group(notice, [])
            reserved.update(ids)
        elif len(rows_in_card) == len(ids):
            availability = _availability(rows_in_card[0], connected, live, known, identities)
            actionable = _can_authorize(rows_in_card, availability)
            if actionable == bool(notice["actionable"]):
                _send_group(notice, rows_in_card, availability, live)
                reserved.update(ids)
            else:
                _finish_group(notice, "superseded")
        else:
            _finish_group(notice, "superseded")
    for apps in _group_rows(rows):
        availability = _availability(apps[0], connected, live, known, identities)
        candidates = [row for row in apps if row["id"] not in reserved
                      and row["notified"] not in {"sent", "group:sent"}
                      and (row["notified"] != "group:info" or _can_authorize([row], availability))]
        for offset in range(0, len(candidates), APPS_PER_CARD):
            _notify_group(candidates[offset:offset + APPS_PER_CARD], availability, live)


def _can_authorize(rows, availability):
    return availability in {"online", "startable"} and all(row["device_id"] and row["installed_path"] for row in rows)


def _notify_group(rows, availability, live):
    first = rows[0]
    actionable = _can_authorize(rows, availability)
    ids = json.dumps(sorted(row["id"] for row in rows))
    signature = hashlib.sha256(json.dumps([ids, actionable]).encode()).hexdigest()
    with flow.db() as conn:
        conn.execute("""INSERT INTO apk_cleanup_notice(signature,jobs,anchor,token,actionable)
                        VALUES(?,?,?,?,?) ON CONFLICT(signature) DO UPDATE SET status='',next_at=0
                        WHERE apk_cleanup_notice.status='superseded'""",
                     (signature, ids, first["job"], secrets.token_urlsafe(32), actionable))
        notice = dict(conn.execute("SELECT * FROM apk_cleanup_notice WHERE signature=?", (signature,)).fetchone())
    _send_group(notice, rows, availability, live)


def _send_group(notice, rows, availability=None, live=None):
    if notice["status"] in {"sent", "failed"} or notice["next_at"] > time.time():
        return
    request = {"job_id": notice["anchor"], "event_id": str(GROUP_OFFSET + notice["id"])}
    if notice["status"] == "queued":
        request["operation"] = "capture_notice_status"
    else:
        first = rows[0]
        name = first["target"][4:] if first["target"].startswith("avd:") else first["serial"]
        request.update(operation="notify_capture", app=name[:120], state="cleanup", stage="设备清理", detail="",
                       approval_token=notice["token"],
                       cleanup_list={"serial": _resolved_row(first, live)["serial"], "availability": availability,
                                     "actionable": bool(notice["actionable"]), "apps": [
                                         {"name": row["name"][:120], "package": row["package"][:220]} for row in rows
                                     ]})
    try:
        outcome = fusion.owner_call(request, timeout=12)["status"]
    except (OSError, ValueError, RuntimeError, KeyError):
        outcome = notice["status"]
    if outcome == "missing":
        outcome = ""
    _finish_group(notice, outcome)


def _finish_group(notice, outcome):
    with flow.db() as conn:
        conn.execute("UPDATE apk_cleanup_notice SET status=?,next_at=? WHERE id=?",
                     (outcome, time.time() + (30 if outcome == "queued" else 120), notice["id"]))
        if outcome == "sent":
            conn.executemany("UPDATE apk_cleanup SET notified=? WHERE id=? AND state='pending'",
                             [("group:sent" if notice["actionable"] else "group:info", key)
                              for key in json.loads(notice["jobs"])])


def worker(stop):
    while not stop.is_set():
        try:
            _discover()
            _device_work()
            _notify()
        except Exception:
            LOG.exception("APK 清理队列暂时不可用")
        stop.wait(8)
