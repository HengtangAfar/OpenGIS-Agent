import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from gis_agent.persistence.json import json_text, text_preview, write_json


SESSION_NAME = re.compile(r"[\w-]{1,80}")


def folder_sessions(root: Path) -> list[str]:
    records = []
    for path in root.glob("*.json"):
        if SESSION_NAME.fullmatch(path.stem) and path.is_file():
            try:
                records.append((path.stat().st_mtime_ns, path.stem))
            except FileNotFoundError:
                continue
    return [name for _, name in sorted(records, reverse=True)]


CONTROL_TOOLS = {"update_plan", "finish_task"}


def message_units(messages: list[dict[str, Any]]) -> list[tuple[int, int]]:
    units = []
    index = 0
    while index < len(messages):
        start = index
        message = messages[index]
        if message["role"] == "tool":
            raise ValueError(f"消息 {index} 是没有对应调用的工具结果。")
        calls = message.get("tool_calls", [])
        pending = {call["id"] for call in calls}
        if len(pending) != len(calls):
            raise ValueError(f"消息 {index} 的调用 ID 重复。")
        index += 1
        while pending:
            if index == len(messages) or messages[index]["role"] != "tool":
                raise ValueError(f"消息 {start} 的工具批次未完成，请先检查已有产物。")
            call_id = messages[index]["tool_call_id"]
            if call_id not in pending:
                raise ValueError(f"消息 {index} 的工具结果无法匹配。")
            pending.remove(call_id)
            index += 1
        units.append((start, index))
    return units


def _head_tail(text: str, head: int = 200, tail: int = 300) -> str:
    if len(text) <= head + tail + 24:
        return text
    omitted = len(text) - head - tail
    return f"{text[:head]}\n...<omitted {omitted} chars>...\n{text[-tail:]}"


def micro_result_view(result: Any, source: dict[str, Any]) -> str:
    """Compact tool_result view for L3 micro_compact without discarding GIS outputs or error roots."""
    view: dict[str, Any] = {"micro_compacted": True, "source": source}
    if isinstance(result, dict):
        for key in (
            "ok", "returncode", "status", "algorithm_id", "path",
            "stdout_path", "stderr_path", "timed_out", "ready", "candidate_id",
            "count", "feature_count", "crs", "warnings", "anomalies", "layout_summary",
        ):
            if key in result:
                view[key] = result[key]
        outputs = result.get("outputs")
        if isinstance(outputs, dict) and outputs:
            view["output_files"] = {str(k): str(v) for k, v in outputs.items()}
        elif isinstance(outputs, list) and outputs:
            paths = [
                item["path"] if isinstance(item, dict) and isinstance(item.get("path"), str) else str(item)
                for item in outputs
            ]
            dirs = [os.path.dirname(p) for p in paths]
            root = ""
            if len(paths) >= 2 and all(dirs):
                try:
                    root = os.path.commonpath(dirs)
                except ValueError:
                    root = ""
            if root:
                view["outputs_root"] = root
                view["output_files"] = [os.path.relpath(p, root) for p in paths]
            else:
                view["output_files"] = paths
        if result.get("ok") is False or result.get("stderr") or result.get("error"):
            if isinstance(result.get("error"), str) and result["error"]:
                view["error"] = _head_tail(result["error"], 200, 300)
            if isinstance(result.get("stderr"), str) and result["stderr"]:
                view["stderr"] = _head_tail(result["stderr"], 200, 300)
    elif isinstance(result, str) and result:
        view["preview"] = _head_tail(result, 200, 300)
    return json_text(view)


def result_view(result: Any, limit: int, source: dict[str, Any], *, tool_name: str | None = None) -> str:
    text = json_text(result)
    if len(text) <= limit or (
        tool_name == "read_file" and isinstance(result, dict) and result.get("ok") is True
        and Path(str(result.get("path"))).name.lower() == "skill.md"
    ):
        return text
    view: dict[str, Any] = {"truncated": True, "source": source}
    if isinstance(result, dict):
        for key in (
            "ok", "returncode", "algorithm_id", "outputs", "path",
            "stdout_path", "stderr_path", "total_characters", "next_start",
            "next_offset", "next_message", "message_index", "session_id",
            "ready", "candidate_id", "review_scope", "status", "issues", "available_evidence",
        ):
            if key in result and len(json_text(result[key])) < limit // 4:
                view[key] = result[key]
    remaining = limit - len(json_text(view)) - 100
    if remaining < 80:
        raise ValueError("结果预览预算不足以容纳来源，请提高 tool_limit。")
    view["preview"] = text_preview(text, remaining // 2)
    return json_text(view)


@dataclass
class SessionStore:
    root: Path
    session_id: str

    def __post_init__(self) -> None:
        if not SESSION_NAME.fullmatch(self.session_id):
            raise ValueError("Session ID 只允许 1 到 80 个文字、数字、下划线或横线。")
        self.root = self.root.resolve()
        if len(self.session_id.encode("utf-8")) > 180:
            raise ValueError("会话名过长，请缩短名称。")
        reserved = re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", self.session_id, re.IGNORECASE)
        if reserved and (os.name == "nt" or not self.path.is_file()):
            raise ValueError("请选择可在不同系统使用的会话名，避开 CON 等系统保留名称。")

    @property
    def path(self) -> Path:
        return self.root / f"{self.session_id}.json"

    @property
    def asset_dir(self) -> Path:
        return self.root / f"{self.session_id}.assets" / "tool_results"

    def asset_path(self, asset: dict[str, Any]) -> Path:
        if asset.get("version") != 1 or asset.get("format") != "json":
            raise ValueError("不支持的结果引用格式。")
        path = (self.root / asset["path"]).resolve()
        if not path.is_relative_to(self.asset_dir.resolve()):
            raise ValueError("工具结果引用超出了当前 Session 目录。")
        return path

    def read_record(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        messages = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(messages, list):
            raise ValueError("Session 顶层必须是消息列表。")
        for message in messages:
            if "asset" in message and not self.asset_path(message["asset"]).is_file():
                raise FileNotFoundError(f"工具结果资产缺失：{message['asset']}")
        return messages

    def load(self) -> list[dict[str, Any]]:
        messages = self.read_record()
        message_units(messages)
        return messages

    def create(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.path.open("x", encoding="utf-8") as file:
            file.write("[]")

    def save(self, messages: list[dict[str, Any]]) -> None:
        write_json(self.path, messages)

    @property
    def context_path(self) -> Path:
        return self.root / f"{self.session_id}.context.json"

    def record_model_call(self, entry: dict[str, Any]) -> None:
        path = self.root / f"{self.session_id}.calls.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json_text(entry) + "\n")

    def read_messages(self, start: int, offset: int = 0, limit: int = 4000) -> dict[str, Any]:
        if start < 0 or offset < 0 or not 1 <= limit <= 8000:
            return {"ok": False, "error": "start、offset 必须非负，limit 在 1 到 8000 之间。"}
        messages = json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(messages, list):
            raise ValueError('Session must contain a message list.')
        if start >= len(messages):
            return {"ok": False, "error": "消息序号超出范围。", "message_count": len(messages)}
        text = json_text(messages[start])
        end = min(offset + limit, len(text))
        return {
            "ok": True, "session_id": self.session_id, "message_index": start,
            "text": text[offset:end], "total_characters": len(text),
            "next_offset": end if end < len(text) else None,
            "next_message": start + 1 if end == len(text) and start + 1 < len(messages) else None,
        }

    def tool_message(
        self, call_id: str, name: str, result: Any, limit: int,
    ) -> dict[str, Any]:
        view_result = result
        if (
            name == "run_python_script"
            and isinstance(result, dict)
            and result.get("ok") is True
            and isinstance(result.get("layout_summary"), dict)
            and result["layout_summary"].get("passed") is True
            and isinstance(inner := result.get("result"), dict)
            and "layout_diagnostics" in inner
        ):
            # Passed figures already summarize diagnostics in layout_summary and save full JSON to manifest.json
            slim_inner = {k: inner[k] for k in ("version", "ok", "files", "preview", "manifest", "figure", "warnings") if k in inner}
            view_result = {**result, "result": slim_inner}
        text = json_text(view_result)
        message = {
            "role": "tool", "tool_call_id": call_id,
            "tool_name": name, "content": text,
        }
        if name == "read_image" and isinstance(result, dict) and result.get("ok"):
            message["images"] = [result["image"]]
        if name not in CONTROL_TOOLS and len(text) > limit:
            path = self.asset_dir / f"{uuid4().hex}.json"
            write_json(path, result)
            message["asset"] = {
                "version": 1, "format": "json",
                "path": path.relative_to(self.root).as_posix(), "characters": len(text),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
            message["content"] = result_view(view_result, limit, {"path": str(path)}, tool_name=name)
        return message

    def _tool_value_and_source(self, message: dict[str, Any], index: int) -> tuple[Any, dict[str, Any]]:
        if "asset" in message:
            path = self.asset_path(message["asset"])
            data = path.read_bytes()
            expected = message["asset"].get("sha256")
            if expected is not None and hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"工具结果资产校验失败：{path}")
            return json.loads(data), {"path": str(path)}
        source = {"path": str(self.path), "message_index": index}
        raw = message.get("content", "")
        if isinstance(raw, str):
            try:
                return json.loads(raw), source
            except json.JSONDecodeError:
                return raw, source
        return raw, source

    def estimate_micro_reclaim(self, messages: list[dict[str, Any]], start: int, end: int) -> int:
        names = {
            call["id"]: call["function"]["name"]
            for message in messages[: max(0, end)]
            for call in message.get("tool_calls", [])
        }
        reclaim = 0
        for index in range(max(0, start), min(len(messages), end)):
            message = messages[index]
            if message["role"] != "tool":
                continue
            name = names.get(message.get("tool_call_id"), message.get("tool_name"))
            if name in CONTROL_TOOLS:
                continue
            orig_content = message.get("content", "")
            if not isinstance(orig_content, str):
                continue
            value, source = self._tool_value_and_source(message, index)
            folded = micro_result_view(value, source)
            if len(folded) < len(orig_content):
                reclaim += len(orig_content) - len(folded)
        return reclaim

    def project(
        self, messages: list[dict[str, Any]], limit: int, *, micro_before: int = 0,
    ) -> list[dict[str, Any]]:
        projected = []
        names = {}
        for index, message in enumerate(messages):
            for call in message.get("tool_calls", []):
                names[call["id"]] = call["function"]["name"]
            item = {
                key: message[key]
                for key in ("role", "content", "tool_calls", "tool_call_id", "name", "reasoning_content", "images")
                if key in message
            }
            if message["role"] == "tool":
                name = names.get(message["tool_call_id"], message.get("tool_name"))
                if index < micro_before and name not in CONTROL_TOOLS:
                    value, source = self._tool_value_and_source(message, index)
                    folded = micro_result_view(value, source)
                    if isinstance(item.get("content"), str) and len(folded) < len(item["content"]):
                        item["content"] = folded
                    item.pop("images", None)
                elif "asset" in message or (name not in CONTROL_TOOLS and len(item["content"]) > limit):
                    value, source = self._tool_value_and_source(message, index)
                    item["content"] = result_view(value, limit, source, tool_name=name)
            projected.append(item)
        return projected
