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
        if path in ("/", "/app.js", "/style.css", "/appearance.js"):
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
            if path.endswith("/visual-review"):
                self.job.update(state="queued", note="复查中")
                return route.fulfill(json={"id": "batch1"})
            if path.endswith("/review"):
                self.job.update(state="queued", shots=[], previous_shots=self.job["shots"])
                return route.fulfill(json={"state": "queued"})
            if path.endswith("/deliver"):
                self.job.update(state="delivered", delivery_eligible=False)
                if self.job.get("scene_policy"):
                    selected = {s["file"]: s for s in self.job["shots"]}
                    self.job["shots"] = [selected[name] for name in req.post_data_json["files"]]
                    self.job["delivery_targets"] = [s["target"] for s in self.job["shots"]]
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
        page.get_by_role("button", name="自动准备截图包").click()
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

    def test_scene_suggestions_allow_optional_failure_and_protect_core(self):
        page = self.page
        self.job.update(state="review", scene_policy={"min": 4, "max": 5, "core": ["flow"]},
                        recommended=[shot(i)["file"] for i in (1, 0, 2, 3)],
                        scene_failures={"auto": "画面重复"}, delivery_eligible=True)
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator('input[name="shot"]:checked')).to_have_count(4)
        expect(page.locator(".scene-spare")).to_contain_text("画面重复")
        expect(page.locator("#approve-delivery")).to_be_enabled()
        page.locator('input[value="page-1.png"]').uncheck()
        expect(page.locator("#approval-status")).to_contain_text("核心功能")
        expect(page.locator("#approve-delivery")).to_be_disabled()
        page.locator('input[value="page-1.png"]').check()
        page.set_viewport_size({"width": 375, "height": 850})
        self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
        page.locator("#approve-delivery").click()
        expect(page.locator(".archive-status")).to_contain_text("平台离线")
        self.assertEqual(self.posts[-1][1]["files"], self.job["recommended"])

    def test_network_wait_keeps_manual_retry_and_removed_conversation(self):
        self.job.update(state="waiting", recovery={"category": "network", "stage": "analysis",
                        "attempt": 1, "limit": 3, "retry_at": "2026-12-27T07:00:00+00:00"}, note="平台模型 HTTP 429")
        self.page.goto(BASE + "#jobs/batch1")
        expect(self.page.locator("#live-progress")).to_contain_text("自动重试 1 / 3")
        expect(self.page.locator("nav")).not_to_contain_text("应用对话")
        expect(self.page.get_by_role("button", name="立即重试")).to_be_visible()

    def test_visual_issues_allow_only_explicit_override(self):
        self.job["shots"][0]["scene_path"] = "direct"
        self.job["shots"][1]["scene_path"] = "fallback"
        self.job.update(scene_policy={"min": 4, "max": 5, "core": ["home"]},
                        recommended=[shot(i)["file"] for i in [0, 1, 2]], delivery_eligible=True,
                        visual_review={"source": "model", "history": [{"action": "retry", "targets": ["settings"],
                                         "outcome": "unchanged"}], "issues": {"settings": {
                            "severity": "reject", "reason": "<img src=x> 弹窗遮挡"}}})
        page = self.page
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator(".visual-summary")).to_contain_text("1 张未推荐")
        expect(page.locator(".review-panel")).to_contain_text("场景直达")
        expect(page.locator(".review-panel")).to_contain_text("常规导航")
        expect(page.locator(".visual-issue")).to_contain_text("<img src=x> 弹窗遮挡")
        expect(page.locator(".visual-issue img")).to_have_count(0)
        expect(page.locator("#approve-delivery")).to_be_disabled()
        page.locator('input[value="page-3.png"]').check()
        page.locator("#approve-delivery").click()
        page.locator("#reselect-shots").click()
        self.assertFalse(self.posts)
        page.set_viewport_size({"width": 375, "height": 850})
        self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
        page.locator("#approve-delivery").click()
        page.locator("#confirm-issues").click()
        expect(page.locator(".archive-status")).to_contain_text("平台离线")
        self.assertEqual(self.posts[-1][1]["confirmed_issues"], ["hash-3"])

    def test_manual_visual_recheck_submits_only_current_revision(self):
        self.job.update(scene_policy={"min": 4, "max": 5, "core": []}, recommended=[],
                        visual_review={"source": "local", "note": "已按本地规则检查"})
        page = self.page
        page.goto(BASE + "#jobs/batch1")
        expect(page.locator(".visual-summary")).to_contain_text("本地检查")
        page.get_by_role("button", name="复查并按需补拍").click()
        expect(page.locator("#live-progress")).to_contain_text("复查中")
        self.assertEqual(self.posts[-1][:2], ("/api/jobs/batch1/visual-review", {"expected_event": 7}))
