from functools import partial
import json
import os
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4

from gis_agent.persistence.evidence import file_digest
from gis_agent.persistence.json import truncate_log
from gis_agent.runtime.inspect_fast import attach_spatial_vitals
from gis_agent.runtime.paths import import_root, package_resource
from gis_agent.runtime.runner import collect_outputs, extract_explicit_paths, run_process
from gis_agent.tools.base import Tool


def run_python_script(
    launcher: Path,
    log_dir: Path,
    script_path: str | None = None,
    arguments: list[str] | None = None,
    *,
    code: str | None = None,
    filename: str | None = None,
    default_script_dir: Path | None = None,
    font_files: tuple[Path, ...] = (),
    timeout_sec: int = 120,
    watch_roots: tuple[Path, ...] = (),
    protected_paths: tuple[Path, ...] = (),
    cancel_event: Event | None = None,
) -> dict[str, Any]:
    if code is not None:
        if not isinstance(code, str) or not code.strip():
            return {"ok": False, "status": "failed", "error": "code 不能为空字符串。"}
        base_dir = (default_script_dir or (watch_roots[0] if watch_roots else log_dir.parent)).expanduser().resolve()
        raw_name = (filename or f"step_{uuid4().hex[:6]}.py").strip()
        if not raw_name.endswith(".py"):
            raw_name += ".py"
        candidate = (Path(raw_name) if Path(raw_name).is_absolute() else base_dir / raw_name).expanduser().resolve()
        resolved_protected = [p.expanduser().resolve() for p in protected_paths] if protected_paths else []
        if any(candidate == root or candidate.is_relative_to(root) for root in resolved_protected):
            return {"ok": False, "status": "failed", "error": f"禁止将脚本写入受保护输入路径：{candidate}"}
        candidate.parent.mkdir(parents=True, exist_ok=True)
        candidate.write_text(code, encoding="utf-8")
        script = candidate
    elif isinstance(script_path, str) and script_path.strip():
        script = Path(script_path).expanduser().resolve()
    else:
        return {"ok": False, "status": "failed", "error": "必须提供 script_path 或 code。"}
    if not script.is_file() or script.suffix.lower() != ".py":
        return {"ok": False, "status": "failed", "error": f"Python 脚本不存在或扩展名不是 .py：{script}"}
    if not launcher.is_file():
        return {"ok": False, "status": "failed", "error": f"Python 启动器不存在：{launcher}"}
    if arguments is not None and (not isinstance(arguments, list) or any(not isinstance(item, str) for item in arguments)):
        return {"ok": False, "status": "failed", "error": "arguments 必须是字符串列表。"}
    if not isinstance(timeout_sec, int) or not 5 <= timeout_sec <= 600:
        return {"ok": False, "status": "failed", "error": "timeout_sec 必须在 5 到 600 秒之间；大规模计算请按瓦片/阶段拆分。"}

    run_log_dir = (log_dir / uuid4().hex).resolve()
    run_log_dir.mkdir(parents=True, exist_ok=True)
    snapshot = run_log_dir / "script.py"
    snapshot.write_bytes(script.read_bytes())
    script_hash = file_digest(snapshot)
    stdout_path = run_log_dir / "stdout.txt"
    stderr_path = run_log_dir / "stderr.txt"
    result_path = run_log_dir / "result.json"
    request_path = run_log_dir / "request.json"
    request_path.write_text(
        json.dumps({"script": str(script), "arguments": arguments or []}, ensure_ascii=False),
        encoding="utf-8",
    )
    entry = package_resource("integrations", "qgis", "script_entry.py")
    execution_guide = package_resource("integrations", "qgis", "execution.md")
    effective_watch = watch_roots or (script.parent,)

    sub_env = dict(os.environ)
    # Strip host PROJ/GDAL vars for plain Python interpreters so bundled wheels use their matching proj.db.
    if launcher.suffix.lower() not in {".bat", ".cmd"}:
        for var in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
            sub_env.pop(var, None)

    outcome = run_process(
        [str(launcher), "-B", str(entry)],
        cwd=script.parent,
        env=sub_env | {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "QT_QPA_PLATFORM": "offscreen",
            "MPLBACKEND": "Agg",
            "GIS_AGENT_PROJECT_ROOT": str(import_root()),
            "GIS_AGENT_SCRIPT_REQUEST": str(request_path),
            "GIS_AGENT_RESULT_PATH": str(result_path),
            **({"GIS_AGENT_FONT_FILES": ";".join(str(path) for path in font_files)} if font_files else {}),
        },
        stdout_path=stdout_path,
        stderr_path=stderr_path,
        timeout_sec=timeout_sec,
        watch_roots=effective_watch,
        protected_paths=protected_paths,
        cancel_event=cancel_event,
    )

    changed = not script.is_file() or file_digest(script) != script_hash
    structured: dict[str, Any] = {}
    if result_path.is_file():
        try:
            structured = {"result": json.loads(result_path.read_text(encoding="utf-8"))}
        except json.JSONDecodeError as error:
            structured = {"error": f"结构化结果不是有效JSON：{error}"}
        structured.update(result_path=str(result_path), result_sha256=file_digest(result_path))

    explicit = extract_explicit_paths(structured.get("result"))
    outputs = collect_outputs(outcome["before_outputs"], outcome["after_outputs"], explicit)
    outputs = [
        item for item in outputs
        if Path(item["path"]) != script and not Path(item["path"]).is_relative_to(run_log_dir)
    ]
    if outcome["status"] == "succeeded" and outputs:
        attach_spatial_vitals(outputs, launcher)
        for item in outputs:
            p_raw = str(item.get("path") or "")
            if p_raw.lower().endswith("manifest.json") and Path(p_raw).is_file():
                try:
                    m = json.loads(Path(p_raw).read_text(encoding="utf-8"))
                    diag = m.get("layout_diagnostics") or {}
                    hyg = diag.get("hygiene") or {}
                    typo = diag.get("typography") or {}
                    warns = [
                        *[k for k, v in hyg.items() if k.endswith("_warning") and v],
                        *[k for k, v in typo.items() if k.endswith("_warning") and v],
                        *(["excessive_margin_warning"] if diag.get("excessive_margin_warning") else []),
                    ]
                    summary_entry: dict[str, Any] = {
                        "passed": len(warns) == 0,
                        "warnings": warns,
                        "fix_hints": (diag.get("fix_hints") or [])[:5],
                        "files": m.get("files"),
                    }
                    if warns:
                        detail_keys = (
                            "text_overlaps", "legend_overlaps", "legend_symbol_mismatches", "scientific_offset_axes",
                            "duplicate_badges", "cluttered_annotations", "chrome_overlaps",
                            "crowded_components", "clipped_texts", "frame_overflow_texts",
                            "subtitle_candidates",
                        )
                        details = {k: hyg[k] for k in detail_keys if hyg.get(k)}
                        if typo.get("non_even_font_sizes"):
                            details["non_even_font_sizes"] = typo["non_even_font_sizes"]
                        if diag.get("excessive_edges"):
                            details["excessive_edges"] = diag["excessive_edges"]
                        if details:
                            summary_entry["details"] = details
                    structured["layout_summary"] = summary_entry
                except Exception:
                    pass

    stderr_raw = stderr_path.read_text(encoding="utf-8", errors="replace")
    stdout_raw = stdout_path.read_text(encoding="utf-8", errors="replace")
    if outcome["returncode"] and "ModuleNotFoundError: No module named 'processing'" in stderr_raw:
        structured["hint"] = f"Processing初始化入口见：{execution_guide}"
    if outcome["cancelled"]:
        structured["error"] = "执行已被用户主动中止，子进程树已清理。"
    elif outcome["timed_out"]:
        structured["error"] = f"脚本执行超过 {timeout_sec} 秒超时限制，进程树已终止。"
    if outcome["tampered_inputs"]:
        structured["error"] = f"检测到受保护输入文件被修改：{outcome['tampered_inputs']}"

    ok = (
        outcome["status"] == "succeeded"
        and not changed
        and "error" not in structured
        and not (isinstance(structured.get("result"), dict) and structured["result"].get("ok") is False)
    )
    if outcome["cancelled"]:
        status = "cancelled"
    elif outcome["timed_out"]:
        status = "timed_out"
    elif ok:
        status = "succeeded"
    else:
        status = "failed"

    return {
        "ok": ok,
        "status": status,
        "timed_out": outcome["timed_out"],
        "cancelled": outcome["cancelled"],
        "elapsed_ms": outcome["elapsed_ms"],
        "returncode": outcome["returncode"],
        "outputs": outputs,
        "stdout": truncate_log(stdout_raw, 2500) if not ok or "result" not in structured else "",
        "stderr": truncate_log(stderr_raw, 3500),
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
        "script_snapshot": str(snapshot),
        "script_sha256": script_hash,
        "script_changed": changed,
        "stdout_sha256": file_digest(stdout_path),
        "stderr_sha256": file_digest(stderr_path),
        **structured,
    }


def inspect_data(
    launcher: Path,
    log_dir: Path,
    source: str | None = None,
    sources: list[str] | None = None,
    *,
    cancel_event: Event | None = None,
) -> dict[str, Any]:
    if (source is None) == (sources is None) or (
        sources is not None and (not sources or any(not isinstance(item, str) for item in sources))
    ):
        return {"ok": False, "error": "请提供 source，或非空 sources 列表，二者选一。"}
    fast_script = package_resource("runtime", "inspect_fast.py")
    script = fast_script if fast_script.is_file() else package_resource("integrations", "qgis", "inspect_data.py")
    result = run_python_script(
        launcher,
        log_dir,
        str(script),
        [source] if source is not None else ["--batch", *sources],
        cancel_event=cancel_event,
    )
    if result["ok"]:
        result["data"] = (
            result.pop("result")
            if "result" in result
            else json.loads(Path(result["stdout_path"]).read_text(encoding="utf-8"))
        )
        del result["stdout"]
    return result


def run_data_check(
    launcher: Path,
    log_dir: Path,
    mode: str,
    *,
    cancel_event: Event | None = None,
    **parameters: Any,
) -> dict[str, Any]:
    script = package_resource("integrations", "qgis", "check_data.py")
    return run_python_script(
        launcher,
        log_dir,
        str(script),
        [json.dumps({"mode": mode, **parameters}, ensure_ascii=False)],
        cancel_event=cancel_event,
    )


def make_qgis_python_tools(
    launcher: Path,
    log_dir: Path,
    font_files: tuple[Path, ...] = (),
    *,
    watch_roots: tuple[Path, ...] = (),
    protected_paths: tuple[Path, ...] = (),
    cancel_event: Event | None = None,
) -> list[Tool]:
    execution_guide = package_resource("integrations", "qgis", "execution.md")
    return [
        Tool(
            name="inspect_data",
            description="快速读取矢量/栅格元信息（CRS、字段、样例、范围、NoData、多图层列表）。批量传 sources。",
            parameters={
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "sources": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                },
                "oneOf": [{"required": ["source"]}, {"required": ["sources"]}],
                "additionalProperties": False,
            },
            function=partial(inspect_data, launcher, log_dir, cancel_event=cancel_event),
        ),
        Tool(
            name="run_python_script",
            description=(
                f"隔离执行 Python 脚本（支持直接传 code+filename 一步写跑，或传已有 script_path；自动捕获产出与 layout_summary）。"
                f"仅在需 PyQGIS Processing 时见：{execution_guide}。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "直接执行的内联 Python 代码（推荐，自动保存并运行）。"},
                    "filename": {"type": "string", "description": "配合 code 的文件名（如 analysis.py）。"},
                    "script_path": {"type": "string", "description": "已有 .py 脚本绝对路径。"},
                    "arguments": {"type": "array", "items": {"type": "string"}},
                    "timeout_sec": {"type": "integer", "minimum": 5, "maximum": 600, "description": "默认120，上限600"},
                },
                "additionalProperties": False,
            },
            function=partial(
                run_python_script,
                launcher,
                log_dir,
                default_script_dir=(watch_roots[0] if watch_roots else log_dir.parent),
                font_files=font_files,
                watch_roots=watch_roots,
                protected_paths=protected_paths,
                cancel_event=cancel_event,
            ),
        ),
        Tool(
            "summarize_fields",
            "统计字段空值、唯一值、极值、汇总及空/无效几何。",
            {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "fields": {"type": "array", "items": {"type": "string"}},
                    "key": {"type": "string"},
                    "check_geometry": {"type": "boolean"},
                },
                "required": ["source", "fields"],
                "additionalProperties": False,
            },
            partial(run_data_check, launcher, log_dir, "fields", cancel_event=cancel_event),
        ),
        Tool(
            "check_spatial_relation",
            "按外键核对同 CRS 两图层空间关系（intersects/within/contains/touches）。",
            {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "reference": {"type": "string"},
                    "foreign_key": {"type": "string"},
                    "reference_key": {"type": "string"},
                    "relation": {"type": "string", "enum": ["intersects", "within", "contains", "touches"]},
                },
                "required": ["source", "reference", "foreign_key", "reference_key"],
                "additionalProperties": False,
            },
            partial(run_data_check, launcher, log_dir, "relations", cancel_event=cancel_event),
        ),
    ]
