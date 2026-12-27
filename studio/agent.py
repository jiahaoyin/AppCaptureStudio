"""Redacted task evidence and read-only compatibility for historical instructions."""
import json
import re


SECRET = re.compile(
    r"(?i)((?:bearer\s+)|(?:(?:api[-_ ]?key|password|access[-_ ]?token|secret)"
    r"""["']?\s*[:=]\s*["']?))([\w./+=-]{6,})"""
)


def redact(text):
    return SECRET.sub(r"\1[已隐藏]", str(text))


def init(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS agent_events (
            id INTEGER PRIMARY KEY, project TEXT NOT NULL, job TEXT NOT NULL,
            turn TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
            content TEXT NOT NULL, at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS agent_project_events ON agent_events(project, id);
        CREATE TABLE IF NOT EXISTS agent_turns (
            id TEXT PRIMARY KEY, project TEXT NOT NULL, request_id TEXT NOT NULL,
            message TEXT NOT NULL, guidance INTEGER NOT NULL, state TEXT NOT NULL,
            event_id INTEGER NOT NULL, UNIQUE(project, request_id)
        );
        CREATE INDEX IF NOT EXISTS agent_turn_state ON agent_turns(state, event_id);
    """)
    conn.execute("""
        INSERT INTO agent_events(project,job,turn,kind,title,content,at)
        SELECT j.project,j.id,'','status',e.message,'',e.at
        FROM jobs j JOIN job_events e ON e.seq=(SELECT max(seq) FROM job_events WHERE job=j.id)
        WHERE json_valid(j.config) AND coalesce(json_extract(j.config,'$.fusion_id'),'')<>''
          AND NOT EXISTS (SELECT 1 FROM agent_events a WHERE a.project=j.project AND a.job=j.id)
        ORDER BY e.seq
    """)


def interrupt(conn):
    # No background chat worker will ever replay a queued legacy message.
    conn.execute("UPDATE agent_turns SET state='interrupted' WHERE state IN ('queued','running')")


def _insert(conn, project, job, turn, kind, title, content):
    from .workflow import now

    return conn.execute(
        "INSERT INTO agent_events(project,job,turn,kind,title,content,at) VALUES (?,?,?,?,?,?,?)",
        (project, job or "", turn or "", kind, redact(title)[:400], redact(content)[:1_200_000], now()),
    ).lastrowid


def record(project, job, turn, kind, title, content=""):
    from .workflow import db

    with db() as conn:
        return _insert(conn, project, job, turn, kind, title, content)


def production_event(conn, project, job, stage, state, note):
    if (stage in {"build", "device", "review", "delivery"} or state in {"attention", "failed", "cancelled"}
            or stage == "capture" and note.startswith(("启动入口已验收", "已保存", "操作已发送", "未定位到"))):
        _insert(conn, project, job, "", "status", note, "")


def production_context(project, commit, *, job=""):
    from .workflow import db

    with db() as conn:
        notes = conn.execute("""
            SELECT event_id,message FROM agent_turns WHERE project=? AND guidance=1 ORDER BY event_id DESC LIMIT 6
        """, (project,)).fetchall()
        prior = conn.execute("""
            SELECT content FROM agent_events
            WHERE project=? AND job<>? AND kind='accepted' AND title=? ORDER BY id DESC LIMIT 2
        """, (project, job, f"已校验方案 · {commit}")).fetchall()
        failures = conn.execute("""
            SELECT content FROM agent_events
            WHERE project=? AND job<>? AND kind='incident' AND title=?
            GROUP BY content ORDER BY max(id) DESC LIMIT 3
        """, (project, job, f"设备失败现场 · {commit}")).fetchall()
    return {
        "guidance_id": notes[0]["event_id"] if notes else 0,
        "operator_guidance": [row["message"] for row in reversed(notes)],
        "previous_validated_summaries": [row["content"] for row in reversed(prior)],
        "previous_device_failures": [json.loads(row["content"]) for row in reversed(failures)],
    }
