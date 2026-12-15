"""Run the batch repair agent through the existing LogoGen model route."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


def run_agent(route, base_url, request):
    launcher = shutil.which("dsh")
    if not launcher:
        raise ValueError("DSH_NOT_INSTALLED")
    workspace = Path(request["workspace"]).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DSH_HOME": str(workspace / "home"), "DSH_TELEMETRY_DISABLED": "1",
           "APPCAPTURE_DSH_BASE": base_url, "APPCAPTURE_DSH_KEY": route["api_key"],
           "APPCAPTURE_DSH_MODEL": route["model"]}
    args = [launcher, "--profile", "headless", "--patch", str(Path(__file__).with_suffix(".yml")),
            "--permission-mode", "read-only", "--approval-policy", "never", "--json"]
    session = request.get("session_id")
    if session and re.fullmatch(r"session-[a-zA-Z0-9-]{1,100}", session):
        args.extend(["--session-id", session])
    prompt = "\n\n".join(m["role"] + "\n" + m["content"] for m in request["messages"])
    try:
        process = subprocess.run([*args, "-"], input=prompt, text=True, encoding="utf-8", errors="replace",
                                 cwd=workspace, env=env, capture_output=True, timeout=235,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError("DSH_TIMEOUT") from None
    events = []
    for line in process.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    final = next((event for event in reversed(events) if event.get("type") == "final"), {})
    reason = final.get("reason") or {}
    if process.returncode or reason.get("kind") == "error":
        code = (reason.get("error") or {}).get("code", "FAILED")
        code = code if isinstance(code, str) and re.fullmatch(r"[A-Z_0-9]{1,40}", code) else "FAILED"
        raise ValueError("DSH_" + code)
    content = (final.get("text") or "").strip()
    if content.startswith("```"):
        content = content.partition("\n")[2].rsplit("```", 1)[0].strip()
    try:
        result = json.loads(content)
    except ValueError:
        raise ValueError("DSH_INVALID_JSON") from None
    session_id = final.get("sessionId")
    if not isinstance(result, dict) or not isinstance(session_id, str) or not re.fullmatch(r"session-[a-zA-Z0-9-]{1,100}", session_id):
        raise ValueError("DSH_INVALID_RESULT")
    return {"result": result, "engine": "dsh", "session_id": session_id, "finish_reason": "stop"}
