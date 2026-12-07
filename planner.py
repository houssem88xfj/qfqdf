"""Strict JSON action planner with one corrective retry."""
from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files as resource_files
from typing import Any, Protocol, Sequence

from oikentic.budget import (
    CHARS_PER_TOKEN_ESTIMATE,
    completion_reserve_tokens,
    estimate_messages_tokens,
    input_budget_tokens,
)


class ChatClient(Protocol):
    """Minimal client contract required by the planner."""

    def chat(self, messages: Sequence[dict[str, str]], json_mode: bool = True) -> str: ...


class PlanningError(RuntimeError):
    """Raised when the model fails to produce a valid action decision."""


_MAX_PLANNER_RESPONSE_CHARS = 32_000


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate JSON object keys instead of silently accepting the last value."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> None:
    """Reject JavaScript-style NaN and Infinity values accepted by Python's parser."""
    raise ValueError(f"non-standard JSON constant: {value}")


@dataclass(slots=True)
class ActionDecision:
    """One structured action selected by the model."""

    thought: str
    action: str
    arguments: dict[str, Any]
    done: bool

    def to_dict(self) -> dict[str, Any]:
        return {"thought": self.thought, "action": self.action,
                "arguments": self.arguments, "done": self.done}


def parse_decision(raw: str, allowed_actions: set[str]) -> ActionDecision:
    """Parse and strictly validate the required four-key JSON object."""
    if not isinstance(raw, str):
        raise PlanningError("استجابة المخطط يجب أن تكون نصاً / Planner response must be text")
    if len(raw) > _MAX_PLANNER_RESPONSE_CHARS:
        raise PlanningError(
            "استجابة المخطط أكبر من الحد / Planner response exceeds the size limit"
        )
    try:
        payload = json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_non_finite,
        )
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
        raise PlanningError(f"JSON غير صالح / Invalid planner JSON: {detail}") from exc
    if not isinstance(payload, dict):
        raise PlanningError("استجابة المخطط يجب أن تكون كائناً / Planner response must be an object")
    required = {"thought", "action", "arguments", "done"}
    if set(payload) != required:
        raise PlanningError("مفاتيح JSON غير مطابقة / JSON keys do not match the required schema")
    thought = payload["thought"]
    action = payload["action"]
    arguments = payload["arguments"]
    done = payload["done"]
    if not isinstance(thought, str) or len(thought) > 1500:
        raise PlanningError("حقل thought غير صالح / Invalid thought field")
    if not isinstance(action, str) or action not in allowed_actions:
        raise PlanningError(f"أداة غير مسموحة / Unknown or disallowed action: {action}")
    if not isinstance(arguments, dict):
        raise PlanningError("arguments يجب أن يكون كائن JSON / arguments must be a JSON object")
    if not isinstance(done, bool):
        raise PlanningError("done يجب أن تكون true أو false / done must be a boolean")
    if done and action != "finish":
        raise PlanningError("إنهاء المهمة يجب أن يستعمل finish / Completion must use the finish tool")
    if not done and action == "finish":
        raise PlanningError("أداة finish تتطلب done=true / finish requires done=true")
    if done and (not isinstance(arguments.get("summary"), str) or not arguments["summary"].strip()):
        raise PlanningError("ملخص finish مطلوب / A non-empty finish summary is required")
    return ActionDecision(thought=thought, action=action, arguments=arguments, done=done)


class Planner:
    """Ask the model for one action per iteration, correcting malformed JSON once."""

    def __init__(self, llm: ChatClient, max_context_tokens: int = 8000) -> None:
        if max_context_tokens < 256:
            raise ValueError("ميزانية السياق صغيرة جداً / Context token budget is too small")
        self.llm = llm
        self.max_context_tokens = max_context_tokens
        self.system_prompt = self._load_prompt("system.md")
        self.planner_prompt = self._load_prompt("planner.md")

    @staticmethod
    def _load_prompt(name: str) -> str:
        try:
            return resource_files("oikentic").joinpath("prompts", name).read_text(encoding="utf-8")
        except (OSError, ModuleNotFoundError):
            raise PlanningError(f"ملف prompt مفقود / Missing prompt file: {name}")

    def next_action(
        self,
        task: str,
        context: str,
        history: Sequence[dict[str, Any]],
        tool_schemas: list[dict[str, Any]],
    ) -> ActionDecision:
        """Generate and validate one action, with exactly one corrective retry."""
        actions = {str(schema["name"]) for schema in tool_schemas}
        compact_history = []
        for item in history[-8:]:
            compact_history.append({
                "action": str(item.get("action", ""))[:100],
                "arguments": json.dumps(item.get("arguments", {}), ensure_ascii=False, default=str)[:1500],
                "observation": str(item.get("observation", ""))[:1500],
            })
        system_content = self.system_prompt + "\n\n" + self.planner_prompt
        payload: dict[str, Any] = {
            "task": task,
            "repository_context": context,
            "recent_history": compact_history,
            "available_tools": tool_schemas,
        }
        # Reserve budget for system text, tools, task, and recent observations.
        fixed_payload = dict(payload)
        fixed_payload["repository_context"] = ""
        fixed_chars = len(system_content) + len(json.dumps(fixed_payload, ensure_ascii=False))
        completion_reserve = completion_reserve_tokens(self.max_context_tokens)
        if completion_reserve >= self.max_context_tokens:
            raise PlanningError("ميزانية الإكمال غير كافية / Insufficient completion budget")
        # Input budget excludes the planned completion and per-message framing reserves.
        allowance = input_budget_tokens(self.max_context_tokens) * CHARS_PER_TOKEN_ESTIMATE - fixed_chars - 256
        if allowance < 0:
            raise PlanningError(
                "تعريف الأدوات والتعليمات يتجاوز ميزانية السياق / "
                "Tool schemas and system instructions exceed the context budget"
            )
        if len(context) > allowance:
            payload["repository_context"] = context[:allowance]
        messages = [
            {"role": "system", "content": system_content},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]
        if estimate_messages_tokens(messages) > input_budget_tokens(self.max_context_tokens):
            raise PlanningError("تجاوزت الرسائل ميزانية السياق / Prompt exceeded the context token budget")
        first = self.llm.chat(messages, json_mode=True)
        try:
            return parse_decision(first, actions)
        except PlanningError as first_error:
            retry_messages = [*messages,
                {"role": "assistant", "content": first[:2000]},
                {"role": "user", "content": (
                    "Your previous response did not match the schema. Correct it once. "
                    "Return exactly one JSON object with keys thought, action, arguments, done. "
                    f"Validation error: {first_error}"
                )},
            ]
            if estimate_messages_tokens(retry_messages) > input_budget_tokens(self.max_context_tokens):
                raise PlanningError("تعذر إعادة المحاولة ضمن ميزانية السياق / JSON correction exceeds context budget")
            second = self.llm.chat(retry_messages, json_mode=True)
            try:
                return parse_decision(second, actions)
            except PlanningError as second_error:
                raise PlanningError(
                    f"فشل تنسيق النموذج بعد محاولتين / Model JSON validation failed twice: {second_error}"
                ) from second_error
