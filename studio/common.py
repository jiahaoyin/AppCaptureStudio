import hashlib
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("APPCAPTURE_DATA", ROOT / ".studio")).resolve()


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run(args, cwd=None, timeout=45, env=None, *, input=None):
    try:
        p = subprocess.run([str(a) for a in args], cwd=cwd, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout, env=env, input=input,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{Path(args[0]).name} 在 {timeout} 秒内未响应") from exc
    if p.returncode:
        raise ValueError((p.stderr or p.stdout).decode("utf-8", "replace")[-2200:].strip()
                         or f"{Path(args[0]).name} 退出码 {p.returncode}")
    return p.stdout


def tool(name):
    exe = shutil.which(name)
    if not exe:
        raise ValueError(f"缺少 {name}，请配置 PATH 并重新启动工作站")
    return exe


def child(root, relative):
    root = root.resolve()
    path = (root / relative).resolve()
    if path == root or not path.is_relative_to(root):
        raise ValueError(f"路径超出目录范围：{relative}")
    return path
