"""Browser regressions for the capture workbench. All HTTP requests are intercepted.

Optional UI suite: install Playwright and a local Chromium browser.
Run: python -m unittest discover -s tests -p test_ui_workflow.py -v
"""
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urlsplit

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


WEB = Path(__file__).resolve().parents[1] / "web"
BASE = "http://capture.test/"
TARGETS = ("home", "flow", "gallery", "settings", "auto")
TITLES = ("首页", "编辑页", "相册页", "设置页", "处理结果")
PHONE = ('<svg xmlns="http://www.w3.org/2000/svg" width="108" height="192">'
         '<rect width="108" height="192" rx="6" fill="#e8eff8"/>'
         '<circle cx="54" cy="75" r="28" fill="#637fdb"/></svg>')


def shot(index):
    return dict(file=f"page-{index}.png", title=TITLES[index], target=TARGETS[index],
                sha256=f"hash-{index}", width=1080, height=1920)


def fixture():
    targets = [dict(id=key, title=title) for key, title in zip(TARGETS, TITLES)]
    return dict(id="batch1", state="attention", project="p1", name="Demo", built=True,
                commit="0123456789", serial="avd:Pixel", device={"serial": "emulator-5554"},
                platform={"app_name": "Demo"}, events=[dict(stage="capture", seq=7, state="attention")],
                note="结果页未通过校验", targets=targets, recipe={"targets": targets},
                delivery_targets=list(TARGETS), delivery_eligible=False,
                shots=[shot(i) for i in range(4)], previous_shots=[dict(shot(4), file="old.png")])


@unittest.skipUnless(sync_playwright, "Optional Playwright UI tests")
class CaptureUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        if not executable:
            for binary in (playwright.chromium.executable_path, shutil.which("chromium"), shutil.which("google-chrome")):
                if binary and Path(binary).is_file() and subprocess.run(
                    [binary, "--version"], capture_output=True, timeout=10
                ).returncode == 0:
                    executable = binary
                    break
        if not executable:
            raise unittest.SkipTest("Local Chromium not installed")
        cls.browser = playwright.chromium.launch(executable_path=executable, headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.job = fixture()
        self.jobs = [self.job]
        self.projects = []
        self.devices, self.avds, self.settings = [], [], {}
        self.posts, self.errors = [], []
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 1050})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(4000)
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.route("**/*", self.route)

    def tearDown(self):
        self.assertFalse(self.errors)

    def route(self, route):
        req = route.request
        url = urlsplit(req.url)
        path = url.path
        if url.hostname != "capture.test":
            self.errors.append("Unexpected origin " + req.url)
            return route.abort()
        if path in ("/", "/app.js", "/style.css", "/appearance.js", "/conversation-components.bundle.js"):
            return route.fulfill(path=WEB / (path.lstrip("/") or "index.html"))
        if path.endswith(".png"):
            return route.fulfill(body=PHONE, content_type="image/svg+xml")
        if path == "/api/environment":
            return route.fulfill(json=dict(devices=self.devices, settings=self.settings, avds={"profiles": self.avds}))
        if path == "/api/state":
            return route.fulfill(json=dict(projects=self.projects, jobs=self.jobs))
        if path == "/api/fusion/material-status":
            return route.fulfill(json={})
        if path == "/api/fusion":
            rows = [dict(app_name=name, feishu_record_id=name, feishu_duplicate_count=1)
                    for name in ("Demo", "Preflight", "Unbound")]
            return route.fulfill(json=dict(rows=rows, channels=[]))
        if path == "/api/jobs/batch1":
            return route.fulfill(json=self.job)
        if req.method == "POST":
            self.posts.append((path, req.post_data_json, url.query))
            if path == "/api/fusion/bind":
                record = req.post_data_json["record"]
                if record == "Unbound":
                    return route.fulfill(status=400, json={"detail": "未找到仓库"})
                return route.fulfill(json={"id": record})
            if path == "/api/jobs":
                self.job.update(state="ready", note="包已就绪", shots=[], previous_shots=[], device=None, serial="")
                self.jobs = [self.job]
                self.jobs.append(dict(id="batch2", project="p2", name="Preflight", state="failed", note="源码缺失"))
                return route.fulfill(json={"ids": ["batch1", "batch2"]})
            if path.endswith("/continue"):
                self.job.update(state="review", shots=[shot(i) for i in reversed(range(5))],
                                delivery_eligible=True, note="请审核")
                return route.fulfill(json={"id": "batch1"})
            if path.endswith("/review"):
                self.job.update(state="queued", shots=[], previous_shots=self.job["shots"])
                return route.fulfill(json={"state": "queued"})
            if path.endswith("/deliver"):
                self.job.update(state="delivered", delivery_eligible=False)
                if not self.job["platform"]:
                    return route.fulfill(json={"handoff": None})
                self.job.update(handoff={"status": "failed", "message": "平台离线"})
                return route.fulfill(status=400, json={"detail": "已归档，平台离线"})
            if path.endswith("/sync"):
                receipt = (dict(status="verified", verified_images=5) if url.query else
                           dict(status="conflict", existing=["old.png"], count=5,
                                directory="demo", confirmation="confirm-123"))
                self.job.update(handoff=receipt)
                return route.fulfill(json=receipt)
        self.errors.append("Unmocked request " + req.url)
        route.abort()

    def test_no_device_partial_queue_and_ready_resume(self):
        page = self.page
        self.jobs = []
        page.goto(BASE + "#fusion")
        run = page.locator('[data-act="runSelected"]')
        expect(run).to_be_disabled()
        page.locator('[data-act="selectMatches"]').click()
        run.click()
        expect(page.locator("#run-selected .device-plan")).to_contain_text("不会自动截图")
        page.get_by_role("button", name="排队准备截图包").click()
        expect(page.locator("#queue-results")).to_contain_text("源码缺失")
        expect(page.locator("#modal-body")).to_contain_text("其中 1 个已失败")
        expect(page.locator("#modal-body")).to_contain_text("未找到仓库")
        self.assertEqual(self.posts[-1][1], {"projects": ["Demo", "Preflight"], "serial": "", "whitepack_batch_id": "", "flutter_version": "3.29.3"})
        expect(page.locator(".fusion-choice:checked")).to_have_count(1)
        expect(page.locator('.fusion-choice[value="Unbound"]')).to_be_checked()
        page.locator('#queue-results a[href="#jobs/batch1"]').click()
        page.locator('[data-act="op:auto"]').click()
        expect(page.locator("#resume-form .primary")).to_be_disabled()
        page.locator("#close").click()
        self.devices = [{"state": "device", "serial": "usb-1", "model": "Pixel"}]
        page.locator('[data-act="op:auto"]').click()
        page.locator("#serial").select_option("usb-1")
        page.locator("#resume-form .primary").click()
        expect(page.locator(".review-panel")).to_be_visible()
        self.assertEqual(self.posts[-1][1], {"serial": "usb-1", "operation": "auto"})

    def test_build_version_is_sent_for_source_and_hidden_for_apk(self):
        self.projects = [dict(id="src", name="源码项目", mode="source"), dict(id="apk", name="已有安装包", mode="apk")]
        self.jobs = []
        page = self.page
        page.goto(BASE + "#projects")
        page.locator('[data-act="batch"]').click()
        apk = page.locator('input[name="project"][value="apk"]')
        source = page.locator('input[name="project"][value="src"]')
        version = page.get_by_label("Flutter 打包版本")
        apk.check()
        expect(version).to_be_hidden()
        source.check()
        expect(version).to_have_value("3.29.3")
        version.select_option("3.44.8")
        page.get_by_role("button", name="排队准备截图包").click()
        expect(page.locator("#queue-results")).to_be_visible()
        self.assertEqual(self.posts[-1][1]["flutter_version"], "3.44.8")

    def test_platform_single_app_can_choose_the_other_sdk(self):
        page = self.page
        page.goto(BASE + "#fusion")
        page.locator('[data-act="bind:Demo"]').click()
        version = page.get_by_label("Flutter 打包版本")
        expect(version).to_have_value("3.29.3")
        version.select_option("3.44.8")
        page.get_by_role("button", name="分析并准备截图包").click()
        expect(page.locator("#modal")).to_be_hidden()
        self.assertEqual(self.posts[-1][1]["flutter_version"], "3.44.8")

    def test_missing_page_retake_review_archive_and_sync_conflict(self):
        page = self.page
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator("#approval-status")).to_contain_text("待补拍：处理结果")
        for box in page.locator('input[name="shot"]').all():
            box.check()
        expect(page.locator("#approve-delivery")).to_be_disabled()
        page.locator("#previous-shots summary").click()
        page.locator("#previous-shots .preview-trigger").click()
        expect(page.locator("#preview-selection")).to_be_hidden()
        page.locator(".preview-close").click()
        page.locator(".missing-shot button").click()
        expect(page.locator("#modal-title")).to_contain_text("只补拍：处理结果")
        expect(page.locator("#serial")).to_be_disabled()
        page.locator("#resume-form .primary").click()
        expect(page.locator('input[name="shot"]')).to_have_count(5)
        self.assertEqual(self.posts[-1][1], {"serial": "avd:Pixel", "operation": "retake:auto"})
        expect(page.locator('input[name="shot"]:checked')).to_have_count(0)
        for box in page.locator('input[name="shot"]').all()[:4]:
            box.check()
        expect(page.locator("#approve-delivery")).to_be_disabled()
        page.locator(".review-gallery .preview-trigger").last.click()
        page.locator("#preview-select").check()
        page.locator(".preview-close").click()
        page.locator("#approve-delivery").click()
        expect(page.locator(".archive-status")).to_contain_text("平台离线")
        self.assertEqual(self.posts[-1][1]["files"], [shot(i)["file"] for i in range(5)])
        expect(page.locator(".page-head .tag")).to_have_text("本地已归档")
        expect(page.locator('input[name="shot"], #approve-delivery, [data-act^="op:"]')).to_have_count(0)
        page.locator('[data-act="sync"]').click()
        expect(page.locator("#replace-screenshots")).to_be_visible()
        self.assertEqual(self.posts[-1][-1], "")
        page.locator("#replace-screenshots .primary").click()
        expect(page.locator(".archive-status")).to_contain_text("已回读校验 5 张截图")
        self.assertEqual(self.posts[-1][-1], "confirmed=confirm-123")
        self.assertEqual(sum(path.endswith("/deliver") for path, _, _ in self.posts), 1)

    def test_local_review_requires_server_validation_and_unchanged_pixels(self):
        page = self.page
        self.job.update(platform=None, targets=self.job["targets"][:4], delivery_targets=list(TARGETS[:4]))
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator('input[name="shot"]')).to_have_count(4)
        for box in page.locator('input[name="shot"]').all():
            box.check()
        expect(page.locator("#approve-delivery")).to_be_disabled()
        self.job.update(state="review", delivery_eligible=True)
        self.job["shots"][0]["sha256"] = "changed"
        page.evaluate("refresh(true)")
        expect(page.locator('input[name="shot"]:checked')).to_have_count(3)
        expect(page.locator("#approve-delivery")).to_be_disabled()
        page.locator('input[name="shot"]').first.check()
        page.get_by_role("button", name="确认并归档").click()
        expect(page.locator(".page-head .tag")).to_have_text("本地已归档")
        expect(page.locator(".archive-status")).to_have_count(0)
        self.assertEqual(len(self.posts), 1)

    def test_diagnosis_is_not_invented_and_mobile_fits(self):
        page = self.page
        self.job.update(state="failed", note="1 validation error for Recipe: targets.1.id duplicate",
                        has_execution_diff=True, execution_contract=True,
                        shots=[], built=False, platform=None, previous_shots=[])
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator(".progress-card .note")).to_contain_text("targets.1.id duplicate")
        expect(page.locator(".progress-card")).not_to_contain_text("多个页面就绪标记")
        expect(page.locator('[data-act="op:auto"]')).to_be_visible()
        expect(page.locator('a[href$="/execution_contract.json"]')).to_be_visible()
        expect(page.locator('a[href$="/execution-diff.json"]')).to_be_visible()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_running_previews_and_legacy_archives_are_read_only(self):
        page = self.page
        self.job.update(state="running", progress_shots=self.job["shots"], shots=[], previous_shots=[])
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator(".review-panel")).to_contain_text("仅供预览")
        expect(page.locator(".review-gallery img")).to_have_count(4)
        expect(page.locator('input[name="shot"], #approve-delivery, [data-act^="op:"]')).to_have_count(0)
        self.job.update(state="delivered", legacy_archive=True, shots=self.job["progress_shots"],
                        delivery_targets=[], progress_shots=[])
        page.evaluate("refresh(true)")
        expect(page.locator(".archive-status")).to_contain_text("只读")
        expect(page.locator(".review-gallery img")).to_have_count(4)
        expect(page.locator('a[href$="store-assets.zip"]')).to_be_visible()
        expect(page.locator('[data-act="sync"], #approve-delivery, input[name="shot"]')).to_have_count(0)

    def test_device_labels_and_dedicated_avd_warning_follow_selection(self):
        page = self.page
        self.avds = [{"name": name, "serials": []} for name in ("Capture", "Dev")]
        self.settings = {"dedicated_capture_avd": "Capture"}
        page.goto(BASE + "#fusion")
        page.locator('[data-act="selectMatches"]').click()
        page.locator('[data-act="runSelected"]').click()
        cta = page.locator("#run-selected .primary")
        expect(cta).to_contain_text("准备截图包")
        capture = page.locator('[value="avd:Capture"]')
        capture.check()
        expect(cta).to_contain_text("采集截图")
        expect(page.locator(".device-plan")).to_contain_text("清除其数据")
        capture.uncheck()
        expect(cta).to_contain_text("准备截图包")
        expect(page.locator(".device-plan")).not_to_contain_text("清除其数据")

    def test_duplicate_pixels_and_explicit_whole_batch_restart(self):
        page = self.page
        shots = [shot(i) for i in range(5)]
        shots[-1]["sha256"] = shots[0]["sha256"]
        self.job.update(state="review", shots=shots, delivery_eligible=False)
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator("#approval-status")).to_contain_text("相同截图")
        expect(page.locator("#approve-delivery")).to_be_disabled()
        page.locator("#whole-batch summary").click()
        page.locator('[data-act="screenshot-review:retake"]').click()
        expect(page.locator("#modal-title")).to_contain_text("整组")
        page.locator("#screenshot-review-form .primary").click()
        expect(page.locator(".page-head .tag")).to_have_text("排队中")
        self.assertEqual(self.posts[-1][1]["decision"], "retake")
        self.assertEqual(self.posts[-1][1]["expected_event"], 7)

    def agent_fixture(self):
        self.agent_queries = []
        self.agent_posts = []
        self.agent_fail_first = False
        self.page.add_init_script("""window.agentStreams = [];
          window.EventSource = class extends EventTarget {
            constructor(url) { super(); this.url = url; window.agentStreams.push(this); queueMicrotask(() => this.onopen?.()); }
            close() { this.closed = true; }
            event(type, data) {
              const event = new MessageEvent(type, {data: JSON.stringify(data)});
              if (type === 'message') this.onmessage?.(event); else this.dispatchEvent(event);
            }
          };
          if (!crypto.randomUUID) Object.defineProperty(crypto,'randomUUID',{value: () => 'fixture-request-0001'});
        """)
        self.page.route("**/api/state", lambda route: route.fulfill(json=dict(jobs=[], projects=[
            dict(id="a", name="应用 A", fusion_id="rec-a"), dict(id="b", name="应用 B", fusion_id="rec-b"),
        ])))

        def record(id, kind, title="", content="", turn="t1", job="", **extra):
            return dict(id=id, kind=kind, title=title, content=content, turn=turn, job=job,
                        at="2026-12-16T07:00:00+00:00", **extra)

        def endpoint(route):
            request = route.request
            url = urlsplit(request.url)
            if request.method == "POST":
                self.agent_posts.append(request.post_data_json)
                if self.agent_fail_first and len(self.agent_posts) == 1:
                    return route.fulfill(status=400, json={"detail": "模拟发送失败"})
                return route.fulfill(json={"turn": "new-turn"})
            if "/events/" in url.path:
                return route.fulfill(json={"content": '{"actual":"request"}'})
            from urllib.parse import parse_qs
            query = parse_qs(url.query)
            surface = query.get("surface", ["all"])[0]
            self.agent_queries.append(surface)
            if surface == "activity":
                events = [record(10, "status", "开始构建", turn="", job="capture1"),
                          record(11, "status", "生成候选", turn="", job="capture1")]
            elif surface == "trace":
                events = [record(3, "request", "模型读取源码")]
            elif url.path.endswith("/a"):
                events = [record(1, "user", content="想核对样例", guidance=1),
                          record(5, "assistant", content="这是我的答复")]
            else:
                events = []
            return route.fulfill(json=dict(events=events, more=False, pending=0, can_send=True, skills=[], tools=[]))

        self.page.route("**/api/agent/**", endpoint)
        self.page.goto(BASE + "#agent/a")

    def test_agent_keeps_chat_trace_and_production_visibly_separate(self):
        self.agent_fixture()
        expect(self.page.get_by_text("这是我的答复")).to_be_visible()
        expect(self.page.get_by_text("已作为生产要求")).to_be_visible()
        self.assertEqual(self.agent_queries, ["chat"])
        self.page.get_by_text("本轮处理详情").click()
        expect(self.page.get_by_text("模型读取源码")).to_be_visible()
        expect(self.page.get_by_text("开始构建")).to_have_count(0)
        self.page.get_by_role("tab", name="任务记录").click()
        expect(self.page.get_by_text("这是我的答复")).to_be_hidden()
        self.page.get_by_text("任务 capture1").click()
        expect(self.page.get_by_text("开始构建")).to_be_visible()
        self.assertEqual(self.page.locator(".agent-activity-events > li").count(), 1)
        self.page.evaluate("""() => window.agentStreams.at(-1).event('message',
          {id:12,job:'capture1',turn:'',kind:'status',title:'实拍完成',at:'2026-12-16T07:01:00+00:00',content:''})""")
        expect(self.page.get_by_text("实拍完成", exact=True)).to_have_count(2)
        expect(self.page.get_by_text("开始构建")).to_be_visible()
        self.page.get_by_role("tab", name="任务记录").press("ArrowLeft")
        self.assertTrue(self.page.evaluate("window.agentStreams.at(-1).closed"))
        expect(self.page.get_by_text("这是我的答复")).to_be_visible()
        self.page.set_viewport_size({"width": 390, "height": 820})
        self.assertLessEqual(self.page.locator("#agent-panel").evaluate("(x) => x.scrollWidth - x.clientWidth"), 1)

    def test_agent_preserves_draft_and_retry_identity_then_finishes_stream(self):
        self.agent_fail_first = True
        self.agent_fixture()
        self.agent_fail_first = True
        field = self.page.get_by_role("textbox", name="给截图智能体发消息")
        field.fill("这个草稿不能丢")
        self.page.get_by_role("link", name="应用 B").click()
        expect(field).to_have_value("")
        self.page.get_by_role("link", name="应用 A").click()
        expect(field).to_have_value("这个草稿不能丢")
        self.page.get_by_role("checkbox", name="作为后续生产要求").check()
        self.page.get_by_role("button", name="发送", exact=True).click()
        expect(self.page.get_by_text("模拟发送失败")).to_be_visible()
        expect(field).to_have_value("这个草稿不能丢")
        self.page.get_by_role("link", name="应用 B").click()
        self.page.get_by_role("link", name="应用 A").click()
        self.page.get_by_role("button", name="重试发送").click()
        expect(field).to_have_value("")
        self.assertEqual(self.agent_posts[0], self.agent_posts[1])
        self.assertTrue(self.agent_posts[1]["guidance"])
        self.page.evaluate("""() => {
          const stream = window.agentStreams.at(-1);
          const fields = {turn:'new-turn', at:'2026-12-16T07:00:00+00:00'};
          stream.event('message', {...fields,id:6,kind:'delta',content:'流式'});
          stream.event('message', {...fields,id:7,kind:'delta',content:'片段'});
        }""")
        expect(self.page.get_by_text("流式片段")).to_be_visible()
        self.page.evaluate("""() => window.agentStreams.at(-1).event('message',
          {turn:'new-turn', at:'2026-12-16T07:00:00+00:00',id:8,kind:'assistant',content:'完整回复'})""")
        expect(self.page.get_by_text("完整回复", exact=True)).to_have_count(1)
        expect(self.page.get_by_text("流式片段")).to_have_count(0)
