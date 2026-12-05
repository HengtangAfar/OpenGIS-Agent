from gis_agent.persistence.executions import ExecutionHistory
from gis_agent.tools.base import Tool


def make_history_tool(history: ExecutionHistory) -> Tool:
    return Tool(
        "execution_history",
        "查询当前会话执行记录、参数、脚本或输出（按 execution_id / query / status 筛选）。",
        {"type": "object", "properties": {
            "execution_id": {"type": "string"}, "query": {"type": "string"},
            "tool": {"type": "string"}, "status": {"type": "string"},
            "offset": {"type": "integer", "minimum": 0},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            "section": {"type": "string", "enum": ["summary", "detail", "arguments", "result", "error", "links", "script", "stdout", "stderr", "request", "traceback"]},
            "cursor": {"type": "integer", "minimum": 0},
            "max_characters": {"type": "integer", "minimum": 512, "maximum": 8000},
        }, "additionalProperties": False}, history.query,
    )
