"""Retry policy for failures surfaced by production stages."""
import re
import subprocess


DELAYS = {
    "network": (15, 60, 180),
    "device": (20, 60, 180),
    "page": (10,),
    "build_timeout": (30,),
}
APPROVAL_RETRY = {*DELAYS, "plan", "interrupted", "terms", "permission"}

NETWORK_ERROR = re.compile(
    r"\b(?:http\s*)?(?:408|429|500|502|503|504)\b|连接失败|连接超时|请求超时|"
    r"connect(?:ion)?(?:[ -]?(?:error|refused|reset|timed? ?out))|"
    r"readtimeout|name resolution|network (?:is )?unreachable|"
    r"socketexception|temporarily unavailable|econnreset|etimedout",
    re.IGNORECASE,
)

ADB_TRANSPORT_CLOSED = re.compile(r"\berror:\s*(?:closed|transport is closing)\b", re.I)
ADB_TRANSPORT_LOST = re.compile(r"\bdevice offline\b|\bdevice '[^']+' not found\b", re.I)


def adb_transport_lost(message):
    return bool(ADB_TRANSPORT_CLOSED.search(message) or ADB_TRANSPORT_LOST.search(message))


def quota_delay(message):
    match = re.search(r"模型额度等待 (\d{1,7}) 秒", message)
    if match and 0 < int(match[1]) <= 31 * 86400:
        return int(match[1])
    if "usage_limit_reached" in message.lower():
        return 5 * 3600


def classify(exc, stage):
    message = str(exc).strip()
    if not isinstance(exc, (ValueError, OSError, subprocess.TimeoutExpired)):
        return "unexpected", f"生产步骤意外中止（{type(exc).__name__}），请查看工作站运行日志"

    if quota_delay(message):
        return "quota", f"模型额度暂不可用，{quota_delay(message)} 秒后自动续跑"
    if message.startswith(("模型收尾返回", "模型网关返回 tool_calls")):
        return "plan", concise(message)
    if message.startswith("上次运行中断"):
        return "interrupted", concise(message)
    if message.startswith("应用运行异常 · "):
        return "app_runtime", concise(message)
    if stage in {"device", "capture"} and message.startswith("应用首启条款待确认"):
        return "terms", concise(message)
    if message.startswith("Android 权限窗口待处理"):
        return "permission", concise(message)
    if stage == "analysis" and message.startswith(("模型方案未通过", "模型输出无法", "模型方案校验需要",
                                                   "本轮模型响应或执行格式补正")):
        return "plan", concise(message)
    if stage == "build" and (isinstance(exc, (TimeoutError, subprocess.TimeoutExpired))
                             or "秒内未响应" in message):
        return "build_timeout", "Flutter 或依赖命令超时，可查看本次构建输出"
    if (
        stage in {"analysis", "resources", "build"}
        and (isinstance(exc, (TimeoutError, ConnectionError)) or NETWORK_ERROR.search(message))
    ):
        return "network", concise(message)
    if stage in {"device", "capture"}:
        if message.startswith("目标应用未取得前台"):
            return "device", concise(message)
        if re.search(r"未授权|unauthorized|权限不足|^当前前台窗口不属于", message, re.I):
            return "configuration", concise(message)
        if ADB_TRANSPORT_CLOSED.fullmatch(message) or (
            message.lower().startswith(("adb:", "adb.exe:")) and ADB_TRANSPORT_CLOSED.search(message)
        ):
            return "device", f"ADB 设备连接中断（{message}）"
        if re.search(r"未连接|启动超时|ADB 恢复超时|device offline|no devices|device .* not found|"
                     r"秒内未响应|失去连接|断开连接|设备暂时不可用|cannot connect to daemon|failed to start daemon", message, re.I):
            return "device", concise(message)
        if "演示内容未就绪 · " in message or message.startswith(("等待页面控件超时", "等待截图页面超时", "页面标记已齐全", "画面近乎纯色", "截图选题校验未通过",
                               "系统选图器已打开", "已点击批次原图", "选图步骤未打开")):
            return "page", concise(message)
    return "configuration", concise(message) if message else type(exc).__name__


def concise(message):
    return message[:500]
