"""Locked benchmark runner for OpenGIS vs Bare Control with 100M cumulative Bailian token guard."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

from openai import OpenAI

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.overnight_v10.evaluator import evaluate_task
from benchmarks.overnight_v10.suite import build_tasks
from gis_agent.application import open_conversation
from gis_agent.config import AppConfig

OUT_ROOT = REPO_ROOT / "outputs" / "overnight_v10"
LEDGER_PATH = OUT_ROOT / "token_ledger.json"
TOKEN_CAP = 100_000_000


def _sha256_tree(root: Path, *, max_bytes: int = 80 * 1024 * 1024) -> dict[str, str]:
    hashes: dict[str, str] = {}
    if not root.exists():
        return hashes
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        st = p.stat()
        if st.st_size > max_bytes:
            hashes[rel] = f"size:{st.st_size}"
            continue
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        hashes[rel] = h.hexdigest()
    return hashes


def measure_static_metrics() -> dict[str, Any]:
    root = REPO_ROOT / "gis_agent"
    py_lines = py_files = 0
    for p in root.rglob("*.py"):
        if "__pycache__" not in p.parts:
            py_files += 1
            py_lines += len(p.read_text(encoding="utf-8", errors="replace").splitlines())
    skill_bytes = skill_lines = skill_files = 0
    for f in (root / "skills").rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts:
            skill_files += 1
            txt = f.read_text(encoding="utf-8", errors="replace")
            skill_bytes += len(txt.encode("utf-8"))
            skill_lines += len(txt.splitlines())

    cfg = AppConfig.from_env(REPO_ROOT)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tcfg = replace(cfg, output_root=Path(td) / "out", session_root=Path(td) / "sess")
        with open_conversation(tcfg, "static_probe") as conv:
            ag = conv.agent
            sys_chars = len(ag.instructions)
            tool_schemas = [t.schema() for t in ag.base_tools]
            tool_chars = len(json.dumps(tool_schemas, ensure_ascii=False))
            tool_count = len(tool_schemas)
    return {
        "gis_agent_py_files": py_files,
        "gis_agent_py_lines": py_lines,
        "skills_files": skill_files,
        "skills_lines": skill_lines,
        "skills_bytes": skill_bytes,
        "turn1_system_chars": sys_chars,
        "turn1_tool_count": tool_count,
        "turn1_tool_schema_chars": tool_chars,
    }


def _update_ledger(run_name: str, added_tokens: int) -> int:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    data = {"cap": TOKEN_CAP, "total_tokens": 0, "runs": []}
    if LEDGER_PATH.is_file():
        data = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    data["total_tokens"] = int(data.get("total_tokens", 0)) + int(added_tokens)
    data["runs"].append({"run": run_name, "tokens": int(added_tokens), "cumulative": data["total_tokens"]})
    LEDGER_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data["total_tokens"]


def _check_budget() -> int:
    if not LEDGER_PATH.is_file():
        return 0
    data = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    total = int(data.get("total_tokens", 0))
    if total >= TOKEN_CAP:
        raise RuntimeError(f"Cumulative token budget cap reached: {total} >= {TOKEN_CAP}")
    return total


def _run_bare_control_task(task: dict[str, Any], cfg: AppConfig) -> dict[str, Any]:
    out_dir = Path(task["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir.parent
    in_dir = Path(task["input_dir"])
    before = _sha256_tree(in_dir)

    client = OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"], base_url=cfg.model.base_url)
    tools = [
        {
            "type": "function",
            "function": {
                "name": "run_python",
                "description": "Execute Python code in the local GIS environment and return stdout/stderr.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string", "description": "Complete Python script to run."},
                        "filename": {"type": "string", "description": "Optional script filename under output_dir."},
                    },
                    "required": ["code"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_dir",
                "description": "List files under a directory.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "finish",
                "description": "Finish the task with final status and summary.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string", "enum": ["completed", "blocked"]},
                        "summary": {"type": "string"},
                    },
                    "required": ["status", "summary"],
                },
            },
        },
    ]

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are a concise GIS engineer. Inspect input data first, write clean Python using available "
                "GeoPython libraries (geopandas, rasterio, shapely, libpysal, esda, matplotlib, cartopy), never modify "
                "read-only input files, and call finish when done. If essential data is missing, call finish(status='blocked')."
            ),
        },
        {"role": "user", "content": task["prompt"]},
    ]

    started = time.perf_counter()
    usage_tot = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "total_tokens": 0}
    status = "failed"
    final_text = ""
    steps = 0
    deadline = started + float(task.get("timeout_sec", 360))

    for step in range(1, 36):
        if time.perf_counter() > deadline:
            status = "timed_out"
            break
        steps = step
        resp = None
        for attempt in range(3):
            try:
                resp = client.chat.completions.create(model=cfg.model.model, messages=messages, tools=tools)
                break
            except Exception as exc:
                if attempt == 2:
                    status = "api_error"
                    final_text = f"{type(exc).__name__}: {exc}"
                    resp = None
                    break
                time.sleep(2 * (attempt + 1))
        if resp is None:
            break
        u = resp.usage
        if u:
            usage_tot["prompt_tokens"] += u.prompt_tokens or 0
            usage_tot["completion_tokens"] += u.completion_tokens or 0
            usage_tot["total_tokens"] += u.total_tokens or 0
            details = getattr(u, "prompt_tokens_details", None)
            if details is not None:
                usage_tot["cached_tokens"] += getattr(details, "cached_tokens", 0) or 0
        msg = resp.choices[0].message
        assistant_msg: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_msg["tool_calls"] = [tc.model_dump() for tc in msg.tool_calls]
        messages.append(assistant_msg)
        if not msg.tool_calls:
            status = "completed"
            final_text = msg.content or ""
            break

        done = False
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            name = tc.function.name
            if name == "run_python":
                fname = args.get("filename") or f"step_{step}.py"
                sp = (out_dir / fname).resolve()
                sp.parent.mkdir(parents=True, exist_ok=True)
                sp.write_text(args["code"], encoding="utf-8")
                p = subprocess.run(
                    [sys.executable, str(sp)],
                    cwd=out_dir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                )
                out = (p.stdout or "")[-3000:] + ("\nSTDERR:\n" + p.stderr[-1500:] if p.stderr else "")
                res_txt = json.dumps({"returncode": p.returncode, "output": out.strip()}, ensure_ascii=False)
            elif name == "list_dir":
                tp = Path(args["path"])
                items = [str(x.relative_to(tp)).replace("\\", "/") for x in sorted(tp.rglob("*")) if x.is_file()][:200] if tp.is_dir() else []
                res_txt = json.dumps({"exists": tp.is_dir(), "files": items}, ensure_ascii=False)
            elif name == "finish":
                status = args.get("status", "completed")
                final_text = args.get("summary", "")
                res_txt = json.dumps({"ok": True}, ensure_ascii=False)
                done = True
            else:
                res_txt = json.dumps({"error": f"unknown tool {name}"}, ensure_ascii=False)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": res_txt})
        if done:
            break

    elapsed = round(time.perf_counter() - started, 2)
    after = _sha256_tree(in_dir)
    clean = before == after
    ev = evaluate_task(task, status=status, final_text=final_text, inputs_unmodified=clean)
    return {
        "task_id": task["id"],
        "status": status,
        "elapsed_seconds": elapsed,
        "steps": steps,
        "usage": usage_tot,
        "inputs_unmodified": clean,
        "score": ev["score"],
        "notes": ev["notes"],
        "breakdown": ev["breakdown"],
    }


def _run_opengis_task(task: dict[str, Any], cfg: AppConfig, run_tag: str) -> dict[str, Any]:
    out_dir = Path(task["output_dir"])
    work_dir = out_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    in_dir = Path(task["input_dir"])
    before = _sha256_tree(in_dir)

    tcfg = replace(cfg, output_root=out_dir, session_root=work_dir / "sessions")
    events: list[dict[str, Any]] = []
    started = time.perf_counter()
    outcome: dict[str, Any] = {"status": "failed", "summary": ""}
    try:
        with open_conversation(
            tcfg,
            f"{run_tag}_{task['id']}",
            task_output_root=True,
            on_event=lambda e: events.append({"type": e.type, **e.payload}),
        ) as conv:
            outcome = conv.send(task["prompt"])
    except Exception as exc:
        outcome = {"status": "error", "summary": f"{type(exc).__name__}: {exc}"}
    elapsed = round(time.perf_counter() - started, 2)
    after = _sha256_tree(in_dir)
    clean = before == after

    usage_tot = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "total_tokens": 0}
    steps = 0
    tool_counts: dict[str, int] = {}
    for ev in events:
        if ev.get("type") == "tool_started":
            tn = ev.get("tool") or "?"
            tool_counts[tn] = tool_counts.get(tn, 0) + 1
        elif ev.get("type") == "model_replied":
            steps += 1
            u = ev.get("usage") or {}
            usage_tot["prompt_tokens"] += u.get("prompt_tokens") or 0
            usage_tot["completion_tokens"] += u.get("completion_tokens") or 0
            usage_tot["total_tokens"] += u.get("total_tokens") or 0
            det = u.get("prompt_tokens_details") or {}
            usage_tot["cached_tokens"] += det.get("cached_tokens") or 0

    status = outcome.get("status", "unknown")
    summary = outcome.get("summary", "")
    (work_dir / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    ev_score = evaluate_task(task, status=status, final_text=summary, inputs_unmodified=clean)
    return {
        "task_id": task["id"],
        "status": status,
        "elapsed_seconds": elapsed,
        "steps": steps,
        "usage": usage_tot,
        "tool_counts": tool_counts,
        "inputs_unmodified": clean,
        "score": ev_score["score"],
        "notes": ev_score["notes"],
        "breakdown": ev_score["breakdown"],
    }


def run_benchmark(mode: str, run_name: str, task_filter: list[str] | None = None) -> dict[str, Any]:
    _check_budget()
    import re
    if not re.fullmatch(r"[A-Za-z0-9._-]+", run_name):
        raise ValueError(f"非法 run_name（仅允许字母/数字/._-）：{run_name!r}")
    cfg = AppConfig.from_env(REPO_ROOT)
    out_base = OUT_ROOT.resolve()
    run_root = (out_base / run_name).resolve()
    if run_root == out_base or not run_root.is_relative_to(out_base):
        raise ValueError(f"run_root 越界：{run_root}")
    if run_root.exists():
        shutil.rmtree(run_root)
    run_root.mkdir(parents=True, exist_ok=True)

    static = measure_static_metrics()
    tasks = build_tasks(run_root)
    if task_filter:
        wanted = set(task_filter)
        tasks = [t for t in tasks if t["id"] in wanted]

    results = []
    tot_tokens = 0
    tot_elapsed = 0.0
    for task in tasks:
        print(f"[RUN] mode={mode} run={run_name} task={task['id']}", flush=True)
        row = _run_bare_control_task(task, cfg) if mode == "bare" else _run_opengis_task(task, cfg, run_name)
        results.append(row)
        tot_tokens += row["usage"]["total_tokens"]
        tot_elapsed += row["elapsed_seconds"]
        print(
            f"  -> status={row['status']} score={row['score']} elapsed={row['elapsed_seconds']}s "
            f"steps={row['steps']} total_tokens={row['usage']['total_tokens']} notes={row['notes']}",
            flush=True,
        )

    cum = _update_ledger(run_name, tot_tokens)
    mean_score = round(sum(r["score"] for r in results) / max(len(results), 1), 2)
    report = {
        "run_name": run_name,
        "mode": mode,
        "static": static,
        "summary": {
            "mean_score": mean_score,
            "total_elapsed_seconds": round(tot_elapsed, 2),
            "total_tokens": tot_tokens,
            "total_prompt_tokens": sum(r["usage"]["prompt_tokens"] for r in results),
            "total_cached_tokens": sum(r["usage"]["cached_tokens"] for r in results),
            "total_completion_tokens": sum(r["usage"]["completion_tokens"] for r in results),
            "cumulative_ledger_tokens": cum,
        },
        "tasks": results,
    }
    out_json = OUT_ROOT / f"{run_name}.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SAVED] {out_json} | mean_score={mean_score} elapsed={tot_elapsed:.2f}s tokens={tot_tokens} cum={cum}", flush=True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="OpenGIS v10 Overnight Locked Benchmark Runner")
    parser.add_argument("--mode", required=True, choices=["opengis", "bare"])
    parser.add_argument("--name", required=True)
    parser.add_argument("--tasks", nargs="+", default=None)
    args = parser.parse_args()
    run_benchmark(args.mode, args.name, args.tasks)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
