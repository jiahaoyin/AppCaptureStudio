from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import ANY, patch

from fastapi.testclient import TestClient

from studio import notifications, server, workflow
from studio.common import save


class NotificationTests(TestCase):
    def setUp(self):
        temporary = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(workflow, "DATA", Path(temporary)))
        workflow.init()
        self.job = "20261201-154701-af1339c2"
        with workflow.db() as conn:
            conn.execute("""INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)""",
                         (self.job,"project","Pawpal","failed","",workflow.now(),"{}","auto",""))
            workflow.record_event(conn,self.job,"failed","历史任务消息","analysis")
        notifications.init()

    def test_current_result_is_sent_and_old_events_are_not_replayed(self):
        self.assertIsNone(notifications._candidate())
        workflow.mark(self.job,"review","截图已准备","review")
        with patch.object(notifications.fusion,"owner_call",side_effect=[
            {"status":"queued"}, {"status":"sent"},
        ]) as bridge:
            self.assertTrue(notifications.send_pending())
            request = bridge.call_args.args[0]
            self.assertEqual(request["state"],"review")
            self.assertNotIn("approval_token",request)
            with workflow.db() as conn:
                conn.execute("UPDATE feishu_notice SET next_at=0")
            self.assertTrue(notifications.check_delivery())
        self.assertEqual(notifications.latest(self.job)["status"],"sent")

    def test_quality_shortfall_lists_available_shots_without_a_failure_alarm(self):
        event = dict(state="attention", stage="review", job=self.job,
                     message="已保留 5 张实拍，推荐 3 张，请核对标记画面、补拍或重新检查")
        detail = notifications._detail(event)
        self.assertIn("已保留 5 张实拍，推荐 3 张", detail)
        self.assertIn("复查并按需补拍", detail)
        self.assertNotIn("最后错误", detail)

    def test_callback_is_bound_to_current_job_and_authenticated_and_idempotent(self):
        workflow.mark(self.job,"failed","配置校验需要处理","analysis")
        with patch.object(workflow,"approval_retry_available",return_value=True), \
             patch.object(workflow,"retry_from_approval",return_value=True) as retry, \
             patch.object(notifications.fusion,"owner_call",return_value={"status":"queued"}) as bridge:
            notifications.send_pending()
            payload = bridge.call_args.args[0]
            event_id = payload["event_id"]
            token = payload["approval_token"]
            body = {"job_id":self.job,"event_id":event_id,"action":"retry"}
            client = TestClient(server.app,base_url="http://127.0.0.1",client=("127.0.0.1",7777))
            self.addCleanup(client.close)
            endpoint = "/api/internal/feishu/decision"
            self.assertEqual(client.post(endpoint,json=body).status_code,403)
            headers = {"Authorization":f"Bearer {token}"}
            self.assertEqual(client.post(endpoint,json=body,headers={
                **headers,"Origin":"http://127.0.0.1:8765",
            }).status_code,403)
            self.assertEqual(client.post(endpoint,json=body,headers=headers).json(),{"status":"applied"})
            self.assertEqual(client.post(endpoint,json=body,headers=headers).json(),{"status":"applied"})
            self.assertEqual(client.post(endpoint,json={**body,"action":"hold"},headers=headers).json(),{"status":"stale"})
            retry.assert_called_once_with(self.job,int(event_id),conn=ANY)

    def test_attention_card_uses_latest_terminal_reason_and_recovery_guidance(self):
        workflow.mark(self.job,"failed","旧分析失败","analysis")
        current = "已达到自动重试上限。等待截图页面超时，未同时看到：Camera Capture、Album Selection"
        workflow.mark(self.job,"attention",current,"capture")
        with patch.object(workflow,"recovery_status",return_value={
            "category":"page","message":"过期的笼统原因",
        }), patch.object(notifications.fusion,"owner_call",return_value={"status":"queued"}) as bridge:
            self.assertTrue(notifications.send_pending())
        payload = bridge.call_args.args[0]
        self.assertEqual(payload["stage"],"采集")
        self.assertTrue(payload["detail"].startswith("最后错误"))
        self.assertIn(current,payload["detail"])
        self.assertIn("完整日志",payload["detail"])
        self.assertNotIn("过期",payload["detail"])
        self.assertNotIn("旧分析失败",payload["detail"])

    def test_diagnostic_card_keeps_only_one_redacted_build_error(self):
        workspace = r"D:\私有 工作区\应用\android\build.gradle"
        url = "https://internal.example.invalid/secret?token=hidden"
        token = "fixture-token-do-not-show"
        message = (
            "Flutter 构建失败\nTraceback (本机调试输出)\nExecution failed for task ':app:compileRelease'.\n"
            "A problem occurred compiling com.pawpal.android"
            f" in {workspace}, upstream={url}, Authorization: Bearer {token}\n"
            "STACK TRACE LINE THAT MUST NOT LEAVE THE WORKSTATION"
        )
        workflow.mark(self.job,"failed",message,"build")
        with patch.object(notifications.fusion,"owner_call",return_value={"status":"queued"}) as bridge:
            self.assertTrue(notifications.send_pending())
        payload = bridge.call_args.args[0]
        self.assertEqual(payload["stage"],"构建")
        self.assertIn("A problem occurred compiling com.pawpal.android",payload["detail"])
        for sensitive in (workspace, url, token, "Traceback", "STACK TRACE"):
            self.assertNotIn(sensitive,payload["detail"])
        self.assertLessEqual(len(payload["detail"]),500)

    def test_delivery_failure_card_reads_latest_failure_receipt(self):
        path = workflow.folder(workflow.get(self.job)) / "platform_receipt.json"
        save(path,{"status":"failed","message":"校验不一致：com.pawpal.android"})
        workflow.mark(self.job,"delivered",notifications.DELIVERY_RETRY_NOTE,"delivery")
        with patch.object(notifications.fusion,"owner_call",return_value={"status":"queued"}) as bridge:
            self.assertTrue(notifications.send_pending())
        payload = bridge.call_args.args[0]
        self.assertEqual(payload["stage"],"交付")
        self.assertIn("LogoGen 入库失败",payload["detail"])
        self.assertIn("最后错误 · 校验不一致：com.pawpal.android",payload["detail"])
