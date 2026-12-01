"""Tool definitions and a registry that validates and executes tool calls safely."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class ToolError(Exception):
    """Expected, user-facing failure (bad date, slot taken...). Message is shown to the LLM."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema object
    handler: Callable[..., dict[str, Any]]

    def schema(self) -> dict[str, Any]:
        """OpenAI-compatible function tool schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None):
        self._tools: dict[str, Tool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Duplicate tool name: {tool.name}")
        self._tools[tool.name] = tool

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Run a tool. Never raises: failures come back as {"ok": False, "error": ...}
        so the agent can recover instead of crashing the request."""
        tool = self._tools.get(name)
        if tool is None:
            return {"ok": False, "error": f"Unknown tool '{name}'. Available: {self.names}"}
        if not isinstance(arguments, dict):
            return {"ok": False, "error": "Arguments must be a JSON object."}

        props = tool.parameters.get("properties", {})
        missing = [p for p in tool.parameters.get("required", []) if arguments.get(p) in (None, "")]
        if missing:
            return {"ok": False, "error": f"Missing required argument(s): {', '.join(missing)}"}
        unknown = [a for a in arguments if a not in props]
        if unknown:
            return {"ok": False, "error": f"Unknown argument(s): {', '.join(unknown)}"}

        try:
            result = tool.handler(**arguments)
        except ToolError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # unexpected bug: hide internals from the LLM/user
            return {"ok": False, "error": f"Internal error in {name}: {type(e).__name__}"}
        return {"ok": True, **result}
