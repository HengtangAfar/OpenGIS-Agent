import argparse
import json
import logging
from pathlib import Path
import sys
from typing import Any, BinaryIO

from gis_agent.config import AppConfig
from gis_agent.integrations.arcgis.client import ArcGISProClient
from gis_agent.integrations.qgis.catalog import load_catalog, make_search_tool
from gis_agent.integrations.qgis.client import QGISClient
from gis_agent.persistence.json import json_text
from gis_agent.runtime.paths import default_project_dir
from gis_agent.runtime.probe import probe_launcher
from gis_agent.skills import skill_index
from gis_agent.tools.arcgis_tool import make_arcgis_tools
from gis_agent.tools.base import Tool
from gis_agent.tools.qgis_alg import make_run_qgis_tool
from gis_agent.tools.qgis_python import make_qgis_python_tools


PROTOCOL_VERSION = "2024-11-05"


def _inspect_skill_detail(name: str | None = None) -> dict[str, Any]:
    items = skill_index()
    if not name or not name.strip():
        return {"ok": True, "skills": items}
    key = name.strip().lower()
    matched = next((item for item in items if str(item.get("name", "")).lower() == key), None)
    if matched is None:
        return {"ok": False, "error": f"未找到技能：{name}", "available": [i.get("name") for i in items]}
    skill_md = Path(str(matched["path"]))
    skill_dir = skill_md.parent
    refs = sorted(str(p.relative_to(skill_dir)).replace("\\", "/") for p in (skill_dir / "references").glob("*") if p.is_file()) if (skill_dir / "references").is_dir() else []
    scripts = sorted(str(p.relative_to(skill_dir)).replace("\\", "/") for p in (skill_dir / "scripts").glob("*.py")) if (skill_dir / "scripts").is_dir() else []
    return {
        "ok": True,
        "skill": matched,
        "references": refs,
        "scripts": scripts,
        "content": skill_md.read_text(encoding="utf-8") if skill_md.is_file() else "",
    }


def _check_cartography_figure(manifest_path: str) -> dict[str, Any]:
    from gis_agent.integrations.plotting.runtime import parse_manifest_hygiene

    parsed = parse_manifest_hygiene(manifest_path)
    if not parsed.get("ok"):
        return parsed
    return {
        "ok": True,
        "passed": parsed["passed"],
        "active_warnings": parsed["warnings"],
        "fix_hints": parsed["fix_hints"],
        "details": parsed.get("details") or {},
        "figure": parsed.get("figure"),
        "files": parsed.get("files"),
    }


def build_harness_tools(project: Path, *, enable_python: bool = True) -> dict[str, Tool]:
    """为 Claude Code / Codex / DeepSeek Harness (`dsh`) 等外部宿主组装确定性 GIS 内环工具集。"""
    config = AppConfig.from_env(project)
    log_dir = config.output_root / "_harness_logs"
    all_py_tools = make_qgis_python_tools(config.python_launcher, log_dir, config.font_files)
    keep_names = {"inspect_data", "summarize_fields", "check_spatial_relation"}
    tools = {tool.name: tool for tool in all_py_tools if tool.name in keep_names}

    if enable_python:
        py_exec = next((t for t in all_py_tools if t.name == "run_python_script"), None)
        if py_exec is not None:
            tools["run_gis_python"] = Tool(
                name="run_gis_python",
                description=(
                    "在隔离配置好的 OpenGIS GeoPython 沙箱中执行单个自包含 Python 分析或制图脚本"
                    "（自动配置 PROJ/GDAL、中文字体、超限超时强杀与产出空间体检）。"
                ),
                parameters=py_exec.parameters,
                function=py_exec.function,
            )

    tools["probe_gis_environment"] = Tool(
        name="probe_gis_environment",
        description="探测当前 GIS Python 解释器、空间科学包、QGIS 与本机 ArcGIS Pro (`arcpy`) 可用性。",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
        function=lambda: {
            "ok": True,
            **probe_launcher(config.python_launcher),
            "arcgis_pro": (
                {
                    "available": True,
                    "version": config.arcgis_pro.version,
                    "propy_launcher": str(config.arcgis_pro.propy_launcher),
                }
                if config.arcgis_pro is not None
                else {"available": False}
            ),
        },
    )
    tools["list_gis_skills"] = Tool(
        name="list_gis_skills",
        description="列出全部专业 GIS Skills；传入 name 时直接返回该技能 SKILL.md 指南及配套 references/scripts 清单。",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string", "description": "可选技能名称，如 'gis-cartography' 或 'gis-vector-and-network'。"}},
            "additionalProperties": False,
        },
        function=lambda name=None: _inspect_skill_detail(name),
    )
    tools["check_cartography_figure"] = Tool(
        name="check_cartography_figure",
        description="读取 export_figure 输出的 manifest.json，返回版面卫生/排版告警及可执行 fix_hints。",
        parameters={
            "type": "object",
            "properties": {"manifest_path": {"type": "string", "description": "manifest.json 的绝对路径。"}},
            "required": ["manifest_path"],
            "additionalProperties": False,
        },
        function=lambda manifest_path: _check_cartography_figure(manifest_path),
    )

    if config.qgis is not None:
        try:
            client = QGISClient(config.qgis.process_launcher)
            catalog = load_catalog(client)
            cache: dict[str, dict[str, Any]] = {}
            tools["search_qgis_tools"] = make_search_tool(catalog, client, cache)
            tools["run_qgis_algorithm"] = make_run_qgis_tool(client, catalog, cache)
        except Exception as exc:
            logging.getLogger(__name__).warning("QGIS MCP tools skipped on startup: %s", exc)

    if config.arcgis_pro is not None:
        try:
            arc_client = ArcGISProClient(config.arcgis_pro.propy_launcher)
            for arc_tool in make_arcgis_tools(arc_client):
                tools[arc_tool.name] = arc_tool
        except Exception as exc:
            logging.getLogger(__name__).warning("ArcGIS Pro MCP tools skipped on startup: %s", exc)

    return tools


class MCPServer:
    """纯标准库 JSON-RPC 2.0 STDIO MCP 服务端，兼容行分隔 JSON 与 Content-Length 帧。"""

    def __init__(self, tools: dict[str, Tool]) -> None:
        self.tools = tools

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        req_id = message.get("id")
        method = message.get("method", "")
        params = message.get("params") or {}

        # JSON-RPC Notification（无 id）：按协议静默处理，不发送响应帧
        if "id" not in message:
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion")
            version = client_version if isinstance(client_version, str) and client_version else PROTOCOL_VERSION
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": version,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "gis-agent-mcp", "version": "9.2.2"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            listed = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "inputSchema": tool.parameters,
                }
                for tool in sorted(self.tools.values(), key=lambda item: item.name)
            ]
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": listed}}
        if method == "tools/call":
            name = params.get("name", "")
            arguments = params.get("arguments") or {}
            if name not in self.tools:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"未知 GIS 工具：{name}"},
                }
            if not isinstance(arguments, dict):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "arguments 必须是 JSON 对象。"},
                }
            try:
                outcome = self.tools[name].run(arguments)
            except Exception as error:
                outcome = {"ok": False, "error": f"{type(error).__name__}: {error}"}
            is_error = bool(isinstance(outcome, dict) and outcome.get("ok") is False)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json_text(outcome)}],
                    "isError": is_error,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"不支持的 MCP 方法：{method}"},
        }

    def serve_stdio(self, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> None:
        inp = stdin if stdin is not None else sys.stdin.buffer
        out = stdout if stdout is not None else sys.stdout.buffer
        while True:
            line = inp.readline()
            if not line:
                break
            stripped = line.strip()
            if not stripped:
                continue
            use_header = False
            if stripped.lower().startswith(b"content-length:"):
                use_header = True
                length = int(stripped.split(b":", 1)[1].strip())
                while True:
                    hdr = inp.readline()
                    if not hdr or hdr in (b"\r\n", b"\n"):
                        break
                raw_body = inp.read(length)
            else:
                raw_body = stripped
            try:
                payload = json.loads(raw_body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON-RPC payload must be a JSON object")
                response = self.handle_message(payload)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"JSON 解析错误：{error}"},
                }
            except Exception as error:
                response = {
                    "jsonrpc": "2.0",
                    "id": payload.get("id") if isinstance(locals().get("payload"), dict) else None,
                    "error": {"code": -32603, "message": f"MCP 内部错误：{error}"},
                }
            if response is not None:
                encoded = json.dumps(response, ensure_ascii=False).encode("utf-8")
                if use_header:
                    out.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded)
                else:
                    out.write(encoded + b"\n")
                out.flush()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="OpenGIS-Agent STDIO MCP Server (QGIS + ArcGIS Pro + GeoPython + Skills)")
    parser.add_argument("--project", type=Path, default=default_project_dir())
    parser.add_argument("--no-python", action="store_true", help="禁用 run_gis_python，仅暴露探测/QGIS/ArcPy/质检原语")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(message)s")
    server = MCPServer(build_harness_tools(args.project, enable_python=not args.no_python))
    server.serve_stdio()


if __name__ == "__main__":
    main()
