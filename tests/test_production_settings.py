import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from httpx import RemoteProtocolError
from PIL import Image
from studio import avd, build_network, fusion, recovery, server, workflow
from studio.common import save
from studio.fusion_runtime import illustration_error
from studio.models import Batch
from studio.seeding import materialize


class BuildProxyTests(TestCase):
    def test_windows_port_changes_are_read_again_and_override_old_gradle_values(self):
        with TemporaryDirectory() as directory:
            data = Path(directory)
            original = data / "global"
            original.mkdir()
            path = original / "gradle.properties"
            properties = b"systemProp.https.proxyHost=127.0.0.1\nsystemProp.https.proxyPort=10808\norg.gradle.parallel=true\n"
            path.write_bytes(properties)
            with patch.object(build_network, "ON_WINDOWS", True), \
                    patch.object(build_network, "_windows_settings", side_effect=[
                        ("127.0.0.1:7897", "localhost;*.example.test"),
                        ("127.0.0.1:7898", ""),
                        ("", ""),
                    ]), patch.object(build_network, "_reachable", return_value=True):
                for port in (7897, 7898, None):
                    env = {"GRADLE_USER_HOME": str(original)}
                    message = build_network.configure(env, data)
                    build_home = Path(env["GRADLE_USER_HOME"])
                    values = dict(line.split("=", 1) for line in (build_home / "gradle.properties").read_text().splitlines() if "=" in line)
                    self.assertEqual(values["org.gradle.parallel"], "true")
                    if port:
                        self.assertEqual(env["HTTPS_PROXY"], f"http://127.0.0.1:{port}")
                        self.assertEqual(values["systemProp.https.proxyPort"], str(port))
                        self.assertIn(str(port), message)
                    else:
                        self.assertNotIn("HTTPS_PROXY", env)
                        self.assertEqual(values["systemProp.https.proxyHost"], "")
                    self.assertIn("localhost", env["NO_PROXY"])
            self.assertEqual(path.read_bytes(), properties)

    def test_unavailable_windows_proxy_uses_reachable_process_value(self):
        with patch.object(build_network, "_windows_settings", return_value=("127.0.0.1:10808", "")), \
                patch.object(build_network, "_reachable", side_effect=lambda endpoint: endpoint[1] == 7897) as probe:
            routes, _, message = build_network._resolve({"HTTPS_PROXY": "http://127.0.0.1:7897"})
        self.assertEqual(routes, {"https": ("127.0.0.1", 7897)})
        self.assertIn("系统代理不可用", message)
        self.assertEqual(probe.call_count, 2)


class ProducerSettingsTests(TestCase):
    def test_dedicated_avd_setting_validates_and_persists(self):
        from studio import preferences

        with TemporaryDirectory() as folder, patch.object(preferences, "DATA", Path(folder)), \
                patch.object(avd, "executable"), patch.object(avd, "saved_names", return_value=["Pixel"]):
            with self.assertRaisesRegex(ValueError, "专用截图 AVD"):
                server.production_settings(None, None, None, "Unknown")
            server.production_settings(None, None, "Pixel", "Pixel")
            self.assertEqual(preferences.current()["dedicated_capture_avd"], "Pixel")
            server.production_settings(None, None, None, "")
            self.assertEqual(preferences.current()["dedicated_capture_avd"], "")
            self.assertEqual(preferences.current()["default_avd"], "Pixel")

    def test_dedicated_avd_rejects_another_instance_even_if_offline(self):
        with patch.object(avd, "running", return_value={"Pixel": ["emulator-5556"]}), \
                patch.object(avd, "host_instances", return_value={"Pixel": {"emulator-5556", "emulator-5582"}}):
            with self.assertRaisesRegex(ValueError, "emulator-5582"):
                avd.single_instance("Pixel", [])

    def test_capture_context_with_a_repository_and_product_copy_skips_whitepack_results(self):
        row = {"app_name": "Joyvia", "feishu_record_id": "record"}
        document = {"text": "Product copy", "source": "protocol"}
        with TemporaryDirectory() as directory, patch.object(fusion, "identity", return_value=row), \
                patch.object(fusion, "owner_call", return_value=document) as owner, \
                patch.object(fusion, "resolve_project", return_value=Path(directory)), \
                patch.object(fusion, "get") as get:
            self.assertEqual(fusion.context("record", directory)["document"], document)
        owner.assert_called_once_with({"operation": "document", "name": "Joyvia"})
        get.assert_not_called()

    def test_whitepack_sync_uses_task_id_and_does_not_enqueue_twice(self):
        task_id = "a" * 32
        snapshot = {"built_at":"2026-12-01 16:00:00","stale":True}
        with patch.object(fusion,"_whitepack_sync_task",None), \
             patch.object(fusion,"_whitepack_sync_started",0), \
             patch.object(fusion.time,"monotonic",return_value=30), \
             patch.object(fusion,"urlopen",return_value=BytesIO(
                 f'{{"task":{{"id":"{task_id}","state":"queued"}}}}'.encode()
             )) as submit, patch.object(fusion,"get",return_value={"state":"running"}) as get:
            self.assertEqual(fusion.refresh_whitepack_if_needed(snapshot),"正在同步飞书")
            self.assertEqual(fusion.refresh_whitepack_if_needed(snapshot,requested=True),"正在同步飞书")
            submit.assert_called_once()
            get.assert_called_once_with(f"/api/platform/tasks/{task_id}")

    def test_image_routing_and_reuse(self):
        def generate(request):
            self.assertEqual((request['provider'],request['model']),('openai_images','test-image'))
            Image.new('RGB',(24,24),'blue').save(request['out'])
            return {'provider':'openai_images','model':'test-image','size':'24x24'}
        with TemporaryDirectory() as tmp,patch.object(fusion,'owner_call',side_effect=generate) as call:
            root=Path(tmp);route=dict(provider='openai_images',model='test-image',ready=True)
            plan={'resources':[dict(kind='illustration',name='source.png',text='A blue original image',delivery='gallery')]}
            result=materialize(plan,root,'abc',root/'out',route)
            self.assertEqual(result['gallery'],['source.png']); self.assertEqual(result['manifest']['images'][0]['sha256'],result['media']['source.png'])
            self.assertEqual(materialize(plan,root,'abc',root/'out',route),result);call.assert_called_once()

    def test_illustration_history_matches_request_and_checks_bytes(self):
        route = dict(provider="openai_images", model="test-image", ready=True)
        item = dict(kind="illustration", name="source.png", text="A blue bag", delivery="gallery")
        plan = {"resources": [item]}

        def generate(request):
            Image.new("RGB", (24, 24), "blue").save(request["out"])
            return {"provider": "openai_images", "model": "test-image", "size": "24x24"}

        with TemporaryDirectory() as tmp, patch.object(fusion, "owner_call", side_effect=generate) as call:
            root = Path(tmp)
            first = root / "batch1/generated"
            second = root / "batch2/generated"
            initial = materialize(plan, root, "abc", first, route, image_history=root)
            reused = materialize(plan, root, "abc", second, route, image_history=root)
            self.assertEqual(reused["media"], initial["media"])
            self.assertEqual(reused["manifest"]["images"][0]["reused_from_job"], "batch1")
            call.assert_called_once()

            changed = {"resources": [{**item, "text": "A red bag"}]}
            materialize(changed, root, "abc", root / "batch3/generated", route, image_history=root)
            for previous in (first, second):
                (previous / "media/source.png").write_bytes(b"invalid")
            materialize(plan, root, "abc", root / "batch4/generated", route, image_history=root)
            self.assertEqual(call.call_count, 3)

    def test_illustration_error_records_safe_actionable_retry_reason(self):
        plan = {"resources": [dict(kind="illustration", name="trail.png", text="Trail shoes")]}
        route = dict(provider="openai_images", model="test-image", ready=True)
        examples = [(RuntimeError("API 返回错误 (HTTP 503): upstream private body"), "HTTP 503", "network"),
                    (RemoteProtocolError("Server disconnected without sending a response"), "RemoteProtocolError", "network"),
                    (RuntimeError("API 返回错误 (HTTP 401): upstream private body"), "HTTP 401", "configuration")]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for error, headline, category in examples:
                with self.subTest(headline=headline), patch.object(fusion, "owner_call", side_effect=ValueError(illustration_error(error))):
                    with self.assertRaisesRegex(ValueError, f"trail.png.*openai_images / test-image.*{headline}") as failure:
                        materialize(plan, root, "abc", root / "generated", route)
                    actual_category, reason = recovery.classify(failure.exception, "resources")
                    self.assertEqual(actual_category, category)
                    self.assertNotIn("upstream private body", reason)

    def test_live_avd_reused_without_another_launch(self):
        device={'state':'device','serial':'emulator-5560'}
        with patch.object(avd,'executable'),patch.object(avd,'saved_names',return_value=['Pixel']),patch.object(avd,'devices',return_value=[device]),patch.object(avd,'running',return_value={'Pixel':[device['serial']]}),patch.object(avd,'booted',return_value=True),patch.object(avd,'save'),patch.object(avd.subprocess,'Popen') as spawn:
            self.assertEqual(avd.ensure('Pixel'),device['serial']);spawn.assert_not_called()

    def test_offline_host_instance_reconnects_without_allocating_a_port(self):
        serial = "emulator-5554"
        with TemporaryDirectory() as directory, patch.object(avd, "DATA", Path(directory)), \
                patch.object(avd, "executable"), patch.object(avd, "saved_names", return_value=["Pixel"]), \
                patch.object(avd, "devices", side_effect=[[{"serial": serial, "state": "offline"}],
                                                        [{"serial": serial, "state": "device"}]]), \
                patch.object(avd, "running", side_effect=[{}, {"Pixel": [serial]}]), \
                patch.object(avd, "host_instances", return_value={"Pixel": {serial}}), \
                patch.object(avd, "booted", return_value=True), patch.object(avd.time, "sleep"), \
                patch.object(avd, "tool", return_value="adb"), patch.object(avd, "run") as reconnect, \
                patch.object(avd, "_start") as start:
            self.assertEqual(avd.ensure("Pixel"), serial)
            reconnect.assert_called_once_with(["adb", "-s", serial, "reconnect"], timeout=5)
            start.assert_not_called()

    def test_host_instance_without_adb_transport_blocks_duplicate_launch(self):
        with TemporaryDirectory() as directory, patch.object(avd, "DATA", Path(directory)), \
                patch.object(avd, "executable"), patch.object(avd, "saved_names", return_value=["Pixel"]), \
                patch.object(avd, "devices", return_value=[]), \
                patch.object(avd, "host_instances", return_value={"Pixel": {"emulator-5554"}}), \
                patch.object(avd, "_start") as start:
            with self.assertRaisesRegex(ValueError, "ADB 恢复超时"):
                avd.ensure("Pixel", timeout=0)
            start.assert_not_called()

    def test_cold_launch_reuses_last_port_and_requests_a_visible_window(self):
        serial = "emulator-5566"
        with TemporaryDirectory() as directory, patch.object(avd, "DATA", Path(directory)), \
                patch.object(avd, "executable", return_value=Path(directory) / "emulator.exe"), \
                patch.object(avd, "saved_names", return_value=["Pixel"]), \
                patch.object(avd, "_last_instance", return_value={"serial": serial}), \
                patch.object(avd, "devices", return_value=[]), \
                patch.object(avd, "running", side_effect=[{}, {"Pixel": [serial]}]), \
                patch.object(avd, "host_instances", return_value={}), \
                patch.object(avd, "free_port", return_value=5566) as allocate, \
                patch.object(avd, "booted", return_value=True), patch.object(avd.time, "sleep"), \
                patch.object(avd.subprocess, "Popen", return_value=Mock(pid=123, **{"poll.return_value": None})) as spawn:
            self.assertEqual(avd.ensure("Pixel"), serial)
            allocate.assert_called_once_with([], 5566)
            self.assertNotIn("-no-window", spawn.call_args.args[0])
            self.assertNotIn("creationflags", spawn.call_args.kwargs)

    def test_batch_assigns_distinct_devices_and_collapses_duplicate_avd_ports(self):
        with TemporaryDirectory() as directory, patch.object(workflow, "DATA", Path(directory)), \
                patch.object(workflow, "inputs", side_effect=lambda project: project), \
                patch.object(avd, "host_instances", return_value={"Pixel": {"emulator-5554", "emulator-5566"}}), \
                patch.object(avd, "devices", return_value=[]):
            workflow.init()
            names = ["A", "B", "C"]
            with workflow.db() as conn:
                conn.executemany("INSERT INTO projects VALUES (?,?)",
                                 [(name, '{"name":"' + name + '"}') for name in names])
            ids = workflow.enqueue(Batch(projects=names, serials=["avd:Pixel", "emulator-5554", "emulator-5566", "usb"]))
            self.assertEqual([workflow.get(key)["serial"] for key in ids], ["avd:Pixel", "usb", "avd:Pixel"])

    def test_batch_pins_flutter_version_for_source_tasks_only(self):
        with TemporaryDirectory() as directory, patch.object(workflow, "DATA", Path(directory)), \
                patch.object(workflow, "source_info", return_value={"commit": "a" * 40}), \
                patch.object(workflow, "flutter_path", side_effect=lambda version: Path(directory) / version / "bin/flutter.bat") as flutter, \
                patch.object(workflow, "identify"):
            workflow.init()
            apk = Path(directory) / "source.apk"
            apk.write_bytes(b"apk")
            project = {"name": "Demo", "source": directory, "adapter": "", "document": ""}
            with workflow.db() as conn:
                conn.executemany("INSERT INTO projects VALUES (?,?)", [
                    ("src", json.dumps({**project, "mode": "source"})),
                    ("apk", json.dumps({**project, "mode": "apk", "source": str(apk)})),
                ])
            old, = workflow.enqueue(Batch(projects=["src"]))
            new, original = workflow.enqueue(Batch(projects=["src", "apk"], flutter_version="3.44.8"))
            configs = [json.loads(workflow.get(job)["config"]) for job in (old, new, original)]
            self.assertEqual([config.get("flutter_version") for config in configs], ["3.29.3", "3.44.8", None])
            self.assertEqual([call.args[0] for call in flutter.call_args_list], ["3.29.3", "3.44.8"])

    def test_unknown_or_ambiguous_avd_never_uses_usb(self):
        with patch.object(avd,'executable'),patch.object(avd,'saved_names',return_value=['Pixel']),patch.object(avd,'devices',return_value=[{'serial':'usb','state':'device'}]),patch.object(avd,'running',return_value={'Pixel':['emulator-5554','emulator-5556']}),patch.object(avd.subprocess,'Popen') as spawn:
            for name in ['Unknown','Pixel']:
                with self.assertRaises(ValueError): avd.ensure(name)
            spawn.assert_not_called()

    def test_whitepack_membership_readback(self):
        members={}
        def owner(action,payload):
            if action=='create':members[payload['name']]=set(payload['apps'])
            elif action=='add':members[payload['name']].update(payload['apps'])
            elif action=='remove':members[payload['name']].difference_update(payload['apps'])
            return {}
        rows=[dict(app_name='Sample App',feishu_record_id='aa',feishu_duplicate_count=1),dict(app_name='Other',feishu_record_id='bb',feishu_duplicate_count=1)]
        def read_platform(path, *, timeout):
            self.assertEqual(path, fusion.CAPTURE_CATALOG_PATH)
            return {"rows": rows, "groups": {"months": [], "apps": [], "legacy": [
                dict(id="legacy:" + name, name=name, apps=sorted(apps), count=len(apps))
                for name, apps in members.items()
            ]}}
        with patch.object(fusion,'_snapshot',None),patch.object(fusion,'_expires',0),patch.object(fusion,'batch_action',side_effect=owner),patch.object(fusion,'get',side_effect=read_platform):
            self.assertEqual(server.manage_batch('create','本周',['aa'])['batch']['count'],1)
            self.assertEqual(server.manage_batch('add','本周',['bb'])['batch']['count'],2)
            self.assertEqual(server.manage_batch('remove','本周',['aa'])['batch']['apps'],['Other'])
            self.assertEqual(fusion.catalog()['rows'][0]['batches'],[])
            with self.assertRaises(ValueError):server.manage_batch('add','本周',[])

    def test_catalog_refreshes_month_membership_and_keeps_last_snapshot_on_error(self):
        rows = [{"app_name": "Sample App", "feishu_record_id": "aa"}]
        groups = {
            "source_ready": True,
            "months": [{"month": "十二月", "label": "十二月", "batches": [{"id": "dev:1", "name": "首批"}]}],
            "apps": [{"app_name": "sample app", "in_whitepack": True, "month": "十二月", "batch_id": "dev:1"}],
            "legacy": [{"id": "legacy:旧", "name": "旧", "apps": ["SAMPLE APP"], "count": 1}],
        }
        with patch.object(fusion, "_snapshot", None), patch.object(fusion, "_expires", 0), \
             patch.object(fusion, "get", return_value={"rows": rows, "groups": groups}) as read:
            first = fusion.catalog()
            read.assert_called_once_with(fusion.CAPTURE_CATALOG_PATH, timeout=3)
            self.assertEqual(first["rows"][0]["batch_ids"], ["legacy:旧", "month:十二月", "dev:1"])
            self.assertEqual(first["rows"][0]["development_batch"], "十二月 / 首批")
            groups["apps"][0]["batch_id"] = ""
            with patch.object(fusion, "get", return_value={"rows": rows, "groups": groups}), \
                 patch.object(fusion, "_expires", 0):
                updated = fusion.catalog()
            self.assertEqual(updated["rows"][0]["batch_ids"], ["legacy:旧", "month:十二月", "unassigned:十二月"])
            self.assertEqual(next(scope["count"] for scope in updated["batch_scopes"] if scope["id"] == "dev:1"), 0)
            with patch.object(fusion, "get", side_effect=ValueError("12345 暂不可用")):
                stale = fusion.catalog(fresh=True, allow_stale=True)
                self.assertEqual(stale["rows"], updated["rows"])
                self.assertEqual(stale["batch_sync_error"], "12345 暂不可用")
                with self.assertRaisesRegex(ValueError, "12345 暂不可用"):
                    fusion.catalog(fresh=True)

    def test_catalog_uses_old_routes_only_when_the_new_route_is_missing(self):
        paths = [fusion.CAPTURE_CATALOG_PATH, "/api/platform/whitepack/snapshot", "/api/platform/month-batches"]
        old_snapshot = {"rows": [{"app_name": "Sample App", "feishu_record_id": "aa"}],
                        "source_mismatch": True, "built_at": "old", "stale": True}
        with patch.object(fusion, "get", side_effect=[fusion.LogoGenHTTPError(paths[0], 404), old_snapshot,
                                                    {"months": [], "apps": [], "legacy": []}]) as read:
            result = fusion._read_catalog()
        self.assertEqual([call.args[0] for call in read.call_args_list], paths)
        self.assertEqual(result["rows"], [])
        self.assertIsNone(result["built_at"])
        with patch.object(fusion, "get", side_effect=fusion.LogoGenHTTPError(paths[0], 500)) as read:
            with self.assertRaisesRegex(ValueError, "500"):
                fusion._read_catalog()
        read.assert_called_once_with(paths[0], timeout=3)

    def test_catalog_uses_same_host_readonly_fallback_during_a_timeout(self):
        saved = {"rows": [{"app_name": "Sample App", "feishu_record_id": "aa"}],
                 "groups": {"months": [], "apps": [], "legacy": []}}
        error = fusion.LogoGenConnectionError("connection timeout")
        for failure in (error, fusion.LogoGenHTTPError(fusion.CAPTURE_CATALOG_PATH, 503)):
            with self.subTest(failure=failure), patch.object(fusion, "BASE", fusion.LOCAL_BASE), \
                    patch.object(fusion, "get", side_effect=failure), patch.object(fusion, "owner_call", return_value=saved) as local:
                result = fusion._read_catalog()
                local.assert_called_once_with({"operation": "capture_catalog"}, timeout=8)
                self.assertTrue(result["catalog_from_local"])
                self.assertEqual(result["rows"][0]["feishu_record_id"], "aa")
        with patch.object(fusion, "BASE", "http://another.invalid"), patch.object(fusion, "get", side_effect=error), \
                patch.object(fusion, "owner_call") as local:
            with self.assertRaises(fusion.LogoGenConnectionError):
                fusion._read_catalog()
        local.assert_not_called()
