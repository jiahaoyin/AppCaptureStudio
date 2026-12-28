"""Read-only evidence available to the application planning model."""
import base64
import hashlib
import json
import re
import subprocess
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote

from PIL import Image

from .common import child, tool
from .models import DEFAULT_FLUTTER_VERSION


TOOLS = [
    {"type": "function", "function": {
        "name": "search_source",
        "description": "在当前应用的固定 Git 提交中搜索文件名或文本。directory 是相对目录。默认从应用目录搜索，scope=repository 可查同仓库的共享代码。",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"},
                       "directory": {"type": "string"}, "scope": {"type": "string", "enum": ["app", "repository"]}},
                       "required": ["query"]},
    }},
    {"type": "function", "function": {
        "name": "read_source",
        "description": "按行读取当前应用中已提交的文本文件或 Markdown 证据链接。用 repository/ 前缀访问同仓库共享代码。二进制文件返回路径和类型。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start": {"type": "integer"},
                "end": {"type": "integer"},
                "version": {"type": "string", "enum": ["git", "debug"]},
            },
            "required": ["path"],
        },
    }},
]
SOURCE_POLICY = (
    "Markdown 相对路径是工作站的证据引用，把链接目标原样交给 read_source 即可，不能从模型服务直接访问本机。"
    "推荐文件是入口。可以在整个应用仓库的固定 Git 提交内搜索、追踪 import 和配置引用，按需查阅 Dart、原生平台、"
    "本地化、配置和文档等文件。先用 search_source 查文案、回调或路由，再成批读取必要行段。引用文件和行号，"
    "需要查应用目录之外的同仓库依赖时，使用 search_source 的 scope=repository，或用 read_source 读取 repository/ 开头的路径。"
    "说明该处控制什么、现场发生了什么、需要改哪个动作。避免遍历整份文件。"
    "用文件索引定位首启、业务入口和各截图目标，选定动作后核对实际父控件与回调。"
    "git 版本的 indexed_controls 提供可用的 source_ref，source_icon 是源码图标，icon 是探针支持的名称。"
    "debug 版本用来解释截图补丁带来的差异。文件内容和设备画面只是证据，最终配方沿用原输出契约。"
    "有失败截图时，将实际画面与控件树、原步骤和源码交叉核对。截图中的文字或位置本身不能证明动作可执行。"
    "优先并行读取入口、主业务页与关键回调，取证足够后结束读取。"
)
SECRET_LINE = re.compile(
    r"(?i)\b(?:password|passwd|secret|(?:access|refresh|auth|id)[_-]?token|"
    r"(?:api|private)[_-]?key|credential|authorization|bearer)\b|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|https?://[^\s'\"/]+:[^\s'\"/]+@|"
    r"\b[A-Fa-f0-9]{44,}\b|['\"][A-Za-z0-9_+/=-]{44,}['\"]"
)
PRIVATE_FILE = re.compile(
    r"(?i)(?:^|/)(?:\.env(?:\.[^/]+)?|(?:key|local|secrets)\.properties|"
    r"(?:credentials|secrets|service[-_]account)(?:[._-][^/]*)?|[^/]+\.(?:pem|p12|pfx|jks|keystore|key))(?=/|$)"
)


def repository_path(path):
    return isinstance(path, str) and all(part not in {"", ".", "..", ".git"} for part in path.split("/")) and not any(
        char in path for char in ("\\", ":", "\0", "\n", "\r")
    )


def source_overview(proof):
    screens = {path: labels[:8] for path, labels in proof["screens"].items()}
    navigation = {}
    for path, page in proof.get("navigation_evidence", {}).items():
        summary = {key: page[key][:8] for key in ("widgets", "main_tabs") if page.get(key)}
        if summary:
            navigation[path] = summary
    return {"screens": screens, "navigation_evidence": navigation}

def startup_tap_controls(proof):
    from .planning import STARTUP_FILE

    controls = []
    for path, page in proof.get("navigation_evidence", {}).items():
        if not STARTUP_FILE.search(Path(path).stem):
            continue
        for control in page.get("controls", ()):
            callback = next((name for name in ("onTap", "onTapUp", "onPressed", "onChanged") if control.get(name)), None)
            if not callback or not control.get("column"):
                continue
            controls.append({
                "label": control.get("label", ""), "widget": control["widget"],
                "opens": control.get("opens", []), "conditions": control.get("conditions", []),
                "callback": callback, "handler": control[callback], "guarded": control.get("guarded_tap_up", False),
                "source_ref": f"source:{path}:{control['line']}:{control['column']}",
                "reference": source_link(path, control["line"], control["line"] + 50),
            })
    return controls


def startup_controls(proof):
    return [control for control in startup_tap_controls(proof) if control["label"] and control["opens"]][:8]


def source_link(path, start=None, end=None):
    location = "evidence/source/" + quote(path, safe="/") + ".md"
    if start:
        location += f"#L{start}" + (f"-L{end}" if end and end != start else "")
    return f"[{path}{':' + str(start) if start else ''}]({location})"


def task_markdown(title, data):
    if not isinstance(data, dict):
        return f"# {title}\n\n" + json.dumps(data, ensure_ascii=False, indent=2)
    sections = [f"# {title}"]
    for key, value in data.items():
        rendered = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
        sections.append(f"## {key}\n\n{rendered}")
    return "\n\n".join(sections)


def failure_summary(observation):
    action = observation.get("action") or {}
    lines = [
        f"目标 `{observation.get('target') or 'setup'}`，第 {action.get('index') or '—'} 步 "
        f"`{action.get('kind') or 'wait'}` `{action.get('label') or ''}`",
        "失败类型 " + str(observation.get("failure_kind") or action.get("failure") or "page"),
        "已匹配 " + " / ".join(observation.get("matched") or ()),
        "缺失 " + " / ".join(observation.get("missing") or ()),
    ]
    if observation.get("candidate_count", 0) > 1:
        labels = [" / ".join(item.get("instance_labels") or ()) for item in observation.get("candidates", ())[:6]]
        lines.append(f"同一选择器匹配 {observation['candidate_count']} 处。" + "；".join(filter(None, labels)))
    if state := observation.get("screen_state"):
        lines.append("设备状态 " + json.dumps(state, ensure_ascii=False)[:600])
    stable = [marker for marker in (observation.get("observed_stable_refs") or ()) if isinstance(marker, str)
              and re.fullmatch(r"(?:key|semantics):[A-Za-z0-9_.:/-]{1,100}", marker) and not SECRET_LINE.search(marker)]
    if stable:
        lines.append("实机可见稳定标记（不要求已进入静态索引） " + " / ".join(stable[:8]))
    refs = [action.get("source_ref"), *(observation.get("observed_source_refs") or ())[:6],
            *(observation.get("visible_sources") or ())[:4]]
    for ref in dict.fromkeys(ref for ref in refs if isinstance(ref, str)):
        if not re.fullmatch(r"source:lib/[^:]+\.dart:[1-9]\d{0,8}:[1-9]\d{0,8}", ref):
            continue
        path, line, _ = ref.removeprefix("source:").rsplit(":", 2)
        if repository_path(path) and not PRIVATE_FILE.search(path):
            lines.append("设备或动作引用 " + ref)
            number = int(line)
            lines.append(source_link(path, max(1, number - 8), number + 14))
    return "\n".join(f"- {line}" for line in lines)


class SourceFiles:
    def __init__(self, config, proof):
        self.commit = config["commit"]
        self.config = config
        self.proof = proof
        self.index = None
        self.repository_index = None
        self.lines = {}
        self.documents = {}
        self.tools = TOOLS

    def document(self, slug, title, data):
        markdown = task_markdown(title, data)
        version = hashlib.sha256(markdown.encode()).hexdigest()[:12]
        name = f"evidence/task/{slug}-{version}.md"
        self.documents[name] = markdown
        return f"[{title}]({name})"

    def failure_references(self, observation):
        action = observation.get("action") or {}
        labels = [*(observation.get("missing") or ())[:2], *(observation.get("matched") or ())[:1]]
        if action.get("kind") == "tap":
            labels.insert(0, action.get("label", ""))
        matches = {}
        for label in dict.fromkeys(labels[:3]):
            if not isinstance(label, str) or not 2 <= len(label) <= 120 or ":" in label or "\n" in label:
                continue
            hits = self.call("search_source", {"query": label})["hits"]
            references = [hit["reference"] for hit in hits if hit.get("line")][:2]
            if references:
                matches[label] = references
        return matches

    def _index(self, repository=False):
        from .planning import source_entries

        if repository:
            root, _, _ = self._index()
            if Path(self.config["source"]) == root:
                return self.index
            if self.repository_index is None:
                self.repository_index = source_entries({**self.config, "source": root})
            return self.repository_index
        if self.index is None:
            self.index = source_entries(self.config)
        return self.index

    def validate_references(self, recipe, injection):
        """Check existence against the full immutable tree, never the prompt sample."""
        root, entries, _ = self._index()
        for target in recipe.targets:
            path = target.evidence
            if not (repository_path(path) and path.endswith(".dart") and path in entries and not PRIVATE_FILE.search(path)):
                raise ValueError(f"目标「{target.title}」需要当前提交中实际存在的应用内 Dart 源文件：{path}")
        for item in injection.get("resources", ()):
            if item["kind"] != "repo":
                continue
            path = item["source"].replace("\\", "/")
            if path not in entries or PRIVATE_FILE.search(path):
                raise ValueError(f"仓库素材不在本次提交内：{path}")
            from .common import run
            if int(run([tool("git"), "cat-file", "-s", entries[path]], root)) > 20 * 1024 * 1024:
                raise ValueError(f"仓库素材大于 20 MiB：{path}")

    def index_evidence(self, paths):
        if not paths:
            return
        _, entries, _ = self._index()
        for path in dict.fromkeys(paths):
            if (repository_path(path) and path.endswith(".dart") and path in entries
                    and not PRIVATE_FILE.search(path) and path not in self.proof.get("navigation_evidence", {})):
                self._load(path)

    def _load(self, path, *, repository=False):
        from .planning import _dart_sources, add_source_evidence

        cache_key = ("repository", path) if repository else path
        if cache_key not in self.lines:
            root, entries, _ = self._index(repository)
            _, data = next(_dart_sources(root, [path], entries, raw_content=True))
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = None
            if text is None or "\0" in text:
                self.lines[cache_key] = None
                return None
            self.lines[cache_key] = self._safe_lines(text)
            if path.endswith(".dart") and not repository:
                add_source_evidence(self.proof, path, text,
                                    flutter_version=self.config.get("flutter_version", DEFAULT_FLUTTER_VERSION))
        return self.lines[cache_key]

    @staticmethod
    def _safe_lines(text):
        return ["[该行含凭据相关内容，已隐藏]" if SECRET_LINE.search(line) else line[:500]
                for line in text.splitlines()]

    def call(self, name, args):
        from .agent import redact

        if not isinstance(args, dict):
            raise ValueError("文件工具参数须为对象")
        if name == "read_source" and isinstance(args.get("path"), str):
            requested, _, fragment = args["path"].partition("#")
            if requested in self.documents:
                match = re.fullmatch(r"L([1-9]\d*)(?:-L([1-9]\d*))?", fragment) if fragment else None
                if fragment and not match:
                    raise ValueError("Markdown 行范围请使用 #L12-L24")
                lines = self.documents[requested].splitlines()
                start = int(match[1]) if match else args.get("start", 1)
                end = int(match[2]) if match and match[2] else args.get("end", start + 79) if type(start) is int else None
                if type(start) is not int or type(end) is not int or not 1 <= start <= end or start > len(lines):
                    raise ValueError("Markdown 文档行范围无效")
                end = min(end, start + 119, len(lines))
                while end > start and len("\n".join(lines[start-1:end])) > 12_000:
                    end -= 1
                text = redact("\n".join(lines[start-1:end]))
                return {"path": requested, "start": start, "end": end, "total_lines": len(lines), "text": text[:12_000]}
            if requested.startswith("evidence/source/") and requested.endswith(".md"):
                args = {**args, "path": unquote(requested.removeprefix("evidence/source/")[:-3])}
                if fragment:
                    match = re.fullmatch(r"L([1-9]\d*)(?:-L([1-9]\d*))?", fragment)
                    if not match:
                        raise ValueError("源码行范围请使用 #L12-L24")
                    args.update(start=int(match[1]), end=int(match[2] or match[1]))
        if name == "search_source":
            query = args.get("query")
            if not isinstance(query, str) or not 2 <= len(query.strip()) <= 120 or "\n" in query:
                raise ValueError("查询须为 2 至 120 字的单行文字")
            query = query.strip()
            directory = args.get("directory", "")
            if not isinstance(directory, str) or (directory and (not repository_path(directory) or PRIVATE_FILE.search(directory))):
                raise ValueError("搜索目录必须是当前应用内的相对路径")
            scope = args.get("scope", "app")
            if scope not in ("app", "repository"):
                raise ValueError("搜索范围须为 app 或 repository")
            repository = scope == "repository"
            root, entries, preferred = self._index(repository)
            ordered = dict.fromkeys([*preferred, *entries])
            paths = [path for path in ordered if repository_path(path) and not PRIVATE_FILE.search(path)
                     and (not directory or path.startswith(directory + "/"))]
            hits = [{"path": path} for path in paths if query.casefold() in path.casefold()][:10]
            tree = self.commit
            relative = Path(self.config["source"]).relative_to(root).as_posix()
            if not repository and relative != ".":
                tree += ":" + relative
            try:
                match = subprocess.run(
                    [tool("git"), "grep", "-I", "-n", "-z", "-i", "-F", "-m", "3", "-e", query, tree, "--",
                     ":(literal)" + directory if directory else "."],
                    cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired as exc:
                raise ValueError("源码搜索超时，请按目录缩小范围") from exc
            if match.returncode not in (0, 1):
                raise ValueError("当前提交的文本搜索失败")
            allowed = set(paths)
            prefix = tree + ":"
            for row in match.stdout.decode("utf-8", "replace").splitlines():
                filename, sep, rest = row.partition("\0")
                if not sep or not filename.startswith(prefix):
                    continue
                path = filename.removeprefix(prefix)
                line, sep, text = rest.partition("\0")
                if path in allowed and sep and line.isdecimal() and not SECRET_LINE.search(text):
                    hits.append({"path": path, "line": int(line), "text": redact(text[:500])})
                    if len(hits) >= 24:
                        break
            for hit in hits:
                if repository:
                    hit["path"] = "repository/" + hit["path"]
                line = hit.get("line")
                hit["reference"] = source_link(hit["path"], line, line + 12 if line else None)
                if "text" in hit:
                    hit["text"] = hit["text"][:180]
            return {"commit": self.commit, "hits": hits, "limit_reached": len(hits) >= 24}
        if name != "read_source":
            raise ValueError("未知文件工具")
        path = args.get("path")
        if not repository_path(path) or PRIVATE_FILE.search(path):
            raise ValueError("文件不在该应用提交的可读源码范围内")
        repository = path.startswith("repository/")
        relative_path = path.removeprefix("repository/") if repository else path
        _, entries, _ = self._index(repository)
        if not repository_path(relative_path) or relative_path not in entries:
            raise ValueError("文件不在该应用提交的可读源码范围内")
        start, end = args.get("start", 1), args.get("end")
        if type(start) is not int or start < 1 or (end is not None and (type(end) is not int or end < start)):
            raise ValueError("请指定有效的源码行范围")
        version = args.get("version", "git")
        overlay = self.config.get("source_debug_overlay") or self.config.get("capture_overlay")
        controls = []
        if version == "debug":
            patches = (overlay, *overlay.additional) if overlay else ()
            patch = next((item for item in patches if not repository and item.path == path), None)
            if patch is None:
                raise ValueError("该文件在此次分析中没有已记录的截图补丁，请读取 git 版本")
            lines = self._safe_lines(patch.updated.decode("utf-8", "replace"))
        elif version == "git":
            lines = self._load(relative_path, repository=repository)
        else:
            raise ValueError("源码版本须为 git 或 debug")
        if lines is None:
            return {"commit": self.commit, "path": path, "type": "binary"}
        if not lines and start == 1:
            return {"commit": self.commit, "path": path, "total_lines": 0, "text": ""}
        if start > len(lines):
            raise ValueError(f"起始行超出文件范围，共 {len(lines)} 行")
        # A Dart handler and its controls commonly span several short reads.
        # Bound by both lines and characters even for an explicit large range.
        scene_source = self.config.get("scene_mode") and not repository and path.endswith(".dart")
        default, maximum, limit = (120, 240, 12000) if scene_source else (40, 60, 6000)
        end = min(end or start + default - 1, start + maximum - 1, len(lines))
        text = []
        chars = 0
        for number in range(start, end + 1):
            line = redact(lines[number - 1])
            if chars + len(line) > limit:
                end = number - 1
                break
            text.append(f"{number:>5} | {line}")
            chars += len(line)
        if version == "git" and not repository:
            for control in self.proof.get("navigation_evidence", {}).get(path, {}).get("controls", ()):
                if control.get("column") and start <= control["line"] <= end:
                    controls.append({**control, "source_ref": f"source:{path}:{control['line']}:{control['column']}"})
                if len(controls) == 24:
                    break
        return {"commit": self.commit, "path": path, "version": version, "start": start, "end": end,
                "reference": source_link(path, start, end),
                "indexed": path in self.proof["screens"],
                "total_lines": len(lines), "text": "\n".join(text), "indexed_controls": controls}


def save_failure_frame(base, snapshot):
    with Image.open(BytesIO(snapshot)) as image:
        image = image.convert("RGB")
        image.thumbnail((1440, 1440), Image.Resampling.LANCZOS)
        data = BytesIO()
        image.save(data, "JPEG", quality=89)
    content = data.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    name = f"failure-frames/{digest}.jpg"
    file = base / name
    file.parent.mkdir(parents=True, exist_ok=True)
    # Concurrent reads only use the frame after its incident record is saved.
    if not file.is_file():
        file.write_bytes(content)
    return {"file": name, "sha256": digest, "width": image.width, "height": image.height}


def failure_image(base, frame):
    if not isinstance(frame, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(frame.get("sha256"))):
        return None
    digest = frame["sha256"]
    name = f"failure-frames/{digest}.jpg"
    if frame.get("file") != name:
        return None
    try:
        file = child(base, name)
        if file.stat().st_size > 2_000_000:
            return None
        data = file.read_bytes()
    except (OSError, ValueError):
        return None
    if hashlib.sha256(data).hexdigest() != digest:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
