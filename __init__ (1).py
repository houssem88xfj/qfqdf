"""Tool registry with JSON schemas and centralized argument validation."""
from __future__ import annotations

from copy import deepcopy
import math
from typing import Any, Callable

from oikentic.safety import Safety
from oikentic.tools import files as file_tools, git, patch as patch_tools, search, shell, tests

ToolFunction = Callable[..., dict[str, Any]]


class ToolRegistry:
    """Register callable tools, publish their schemas, and validate dispatch input."""

    def __init__(self, safety: Safety) -> None:
        self.safety = safety
        self._tools: dict[str, ToolFunction] = {
            "list_files": lambda **kw: file_tools.list_files(safety, **kw),
            "read_file": lambda **kw: file_tools.read_file(safety, **kw),
            "write_file": lambda **kw: file_tools.write_file(safety, **kw),
            "apply_patch": lambda **kw: patch_tools.apply_patch(safety, **kw),
            "search_code": lambda **kw: search.search_code(safety, **kw),
            "run_command": lambda **kw: shell.run_command(safety, **kw),
            "run_tests": lambda **kw: tests.run_tests(safety, **kw),
            "git_status": lambda **kw: git.git_status(safety),
            "git_diff": lambda **kw: git.git_diff(safety),
            "git_commit": lambda **kw: git.git_commit(safety, **kw),
            "finish": lambda **kw: finish(**kw),
        }
        self._schemas = (
            file_tools.SCHEMAS + search.SCHEMAS + shell.SCHEMAS + tests.SCHEMAS + git.SCHEMAS
            + [{
                "name": "finish",
                "description": "Finish the task and return a summary.",
                "parameters": {
                    "type": "object",
                    "properties": {"summary": {"type": "string", "minLength": 1, "maxLength": 4000}},
                    "required": ["summary"],
                    "additionalProperties": False,
                },
                "returns": {"type": "object"},
            }]
        )
        self._schemas_by_name = {schema["name"]: schema for schema in self._schemas}

    @property
    def schemas(self) -> list[dict[str, Any]]:
        """Return a copy of the JSON schemas advertised to the model."""
        return deepcopy(self._schemas)

    @staticmethod
    def _validate_value(value: Any, specification: dict[str, Any], location: str) -> None:
        """Validate supported JSON Schema constraints without a third-party validator."""
        expected = specification.get("type")
        expected_types = expected if isinstance(expected, list) else [expected]
        checks = {
            "string": lambda item: isinstance(item, str),
            "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
            "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
            "boolean": lambda item: isinstance(item, bool),
            "null": lambda item: item is None,
            "object": lambda item: isinstance(item, dict),
            "array": lambda item: isinstance(item, list),
        }
        if expected_types and not any(checks[t](value) for t in expected_types if t in checks):
            raise TypeError(f"نوع وسيط غير صالح {location} / Invalid type at {location}: {expected_types}")
        if "enum" in specification and value not in specification["enum"]:
            raise ValueError(f"قيمة غير مسموحة {location} / Value is not allowed at {location}")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"قيمة رقمية غير منتهية {location} / Non-finite number at {location}")
            if "minimum" in specification and value < specification["minimum"]:
                raise ValueError(f"قيمة أصغر من الحد {location} / Value below minimum at {location}")
            if "maximum" in specification and value > specification["maximum"]:
                raise ValueError(f"قيمة أكبر من الحد {location} / Value above maximum at {location}")
        if isinstance(value, str):
            if "minLength" in specification and len(value) < specification["minLength"]:
                raise ValueError(f"نص قصير جداً {location} / String too short at {location}")
            if "maxLength" in specification and len(value) > specification["maxLength"]:
                raise ValueError(f"نص طويل جداً {location} / String too long at {location}")
        if isinstance(value, list):
            if "minItems" in specification and len(value) < specification["minItems"]:
                raise ValueError(f"عناصر أقل من الحد {location} / Too few items at {location}")
            if "maxItems" in specification and len(value) > specification["maxItems"]:
                raise ValueError(f"عناصر أكثر من الحد {location} / Too many items at {location}")
            item_schema = specification.get("items")
            if isinstance(item_schema, dict):
                for index, item in enumerate(value):
                    ToolRegistry._validate_value(item, item_schema, f"{location}[{index}]")
        if isinstance(value, dict):
            properties = specification.get("properties", {})
            required = specification.get("required", [])
            missing = [key for key in required if key not in value]
            if missing:
                raise ValueError(f"حقول مطلوبة مفقودة {location} / Missing required fields at {location}: {missing}")
            if specification.get("additionalProperties") is False:
                unknown = [key for key in value if key not in properties]
                if unknown:
                    raise ValueError(f"حقول غير معروفة {location} / Unknown fields at {location}: {unknown}")
            for key, item in value.items():
                if key in properties:
                    ToolRegistry._validate_value(item, properties[key], f"{location}.{key}")

    def _validate_arguments(self, name: str, arguments: dict[str, Any]) -> None:
        schema = self._schemas_by_name[name]["parameters"]
        self._validate_value(arguments, schema, name)

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Validate and dispatch one registered tool; unknown names are rejected."""
        if name not in self._tools:
            raise KeyError(f"أداة غير معروفة / Unknown tool: {name}")
        if not isinstance(arguments, dict):
            raise TypeError(
                "وسائط الأداة يجب أن تكون كائن JSON / "
                "Tool arguments must be a JSON object"
            )
        self._validate_arguments(name, arguments)
        return self._tools[name](**arguments)


def finish(summary: str) -> dict[str, Any]:
    """Return a terminal task summary to the agent loop."""
    if not summary.strip():
        raise ValueError("الملخص لا يمكن أن يكون فارغاً / Summary cannot be empty")
    return {"finished": True, "summary": summary}
