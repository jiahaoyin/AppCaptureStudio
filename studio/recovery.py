"""Retry policy for failures surfaced by production stages."""
import re
import subprocess


DELAYS = {
    "network": (15, 60, 180),
    "device": (20, 60, 180),
    "page": (10,),
    "build_timeout": (30,),
}
APPROVAL_RETRY = {*DELAYS, "plan", "interrupted", "terms"}

NETWORK_ERROR = re.compile(
    r"\b(?:http\s*)?(?:408|429|500|502|503|504)\b|连接失败|连接超时|请求超时|"
    r"connect(?:ion)?(?:[ -]?(?:error|refused|reset|timed? ?out))|"
    r"readtimeout|name resolution|network (?:is )?unreachable|"
    r"socketexception|temporarily unavailable|econnreset|etimedout",
    re.IGNORECASE,
)


def classify(exc, stage):
    message = str(exc).strip()
    if not isinstance(exc, (ValueError, OSError, subprocess.TimeoutExpired)):
        return "unexpected", f"生产步骤意外中止（{type(exc).__name__}），请查看工作站运行日志"

    if message.startswith("上次运行中断"):
        return "interrupted", concise(message)
    if stage in {"device", "capture"} and message.startswith("应用首启条款待确认"):
        return "terms", concise(message)
    if stage == "analysis" and message.startswith(("模型方案未通过", "模型输出无法", "模型方案校验需要")):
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
        if re.search(r"未授权|unauthorized|权限不足|^当前前台窗口不属于", message, re.I):
            return "configuration", concise(message)
        if message.casefold() in {"error: closed", "error: transport is closing"}:
            return "device", f"ADB 设备连接中断（{message}）"
        if re.search(r"未连接|启动超时|device offline|no devices|device .* not found|"
                     r"秒内未响应|失去连接|断开连接|设备暂时不可用", message, re.I):
            return "device", concise(message)
        if message.startswith(("等待页面控件超时", "等待截图页面超时", "画面近乎纯色",
                               "系统选图器已打开", "已点击批次原图", "选图步骤未打开")):
            return "page", concise(message)
    return "configuration", concise(message) if message else type(exc).__name__


def concise(message):
    return message[:500]
