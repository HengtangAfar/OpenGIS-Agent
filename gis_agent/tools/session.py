from gis_agent.persistence.sessions import SessionStore
from gis_agent.tools.base import Tool


def make_session_tool(store: SessionStore) -> Tool:
    return Tool(
        name="read_session_messages",
        description="按序号分段读取当前会话原消息。",
        parameters={
            "type": "object",
            "properties": {
                "start": {"type": "integer", "minimum": 0},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 8000},
            },
            "required": ["start"], "additionalProperties": False,
        },
        function=store.read_messages,
    )