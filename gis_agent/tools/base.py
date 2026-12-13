from dataclasses import dataclass
from functools import partial
from inspect import signature
from typing import Any, Callable


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    function: Callable[..., Any]
    execution_metadata: dict[str, Any] | None = None

    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def run(self, arguments):
        if not isinstance(arguments, dict):
            return {"ok": False, "error": "工具参数必须是 JSON 对象。"}
        if isinstance(self.function, partial) and self.function.keywords:
            protected = sorted(set(self.function.keywords) & set(arguments))
            if protected:
                return {"ok": False, "error": f"禁止覆盖框架受保护参数：{', '.join(protected)}"}
        if self.parameters.get("additionalProperties") is False and isinstance(self.parameters.get("properties"), dict):
            extra = sorted(set(arguments) - set(self.parameters["properties"]))
            if extra:
                return {"ok": False, "error": f"存在未声明的工具参数：{', '.join(extra)}"}
        try:
            signature(self.function).bind(**arguments)
        except TypeError as error:
            return {"ok": False, "error": f"工具参数不匹配：{error}"}
        return self.function(**arguments)
