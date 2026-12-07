"""Repository-aware context selection with an approximate token budget."""
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Sequence

from oikentic.budget import CHARS_PER_TOKEN_ESTIMATE, estimate_text_tokens
from oikentic.config import AgentConfig
from oikentic.memory import MemoryStore
from oikentic.safety import Safety
from oikentic.tools.files import list_files, read_file

_TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".toml", ".yaml", ".yml", ".json", ".ini", ".cfg",
    ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".scss", ".sh", ".bat",
    ".ps1", ".sql", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".cs",
}
_WORD = re.compile(r"[\w.-]{2,}", re.UNICODE)
_STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "then", "add",
    "create", "make", "please", "file", "test", "function", "project", "code",
    "من", "على", "الى", "إلى", "في", "عن", "هذا", "هذه", "ثم", "قم", "اضف", "أضف",
    "ملف", "مشروع", "الكود", "اختبار", "دالة", "يرجى", "الى", "حتى",
}


def estimate_tokens(text: str) -> int:
    """Estimate tokens conservatively; exact counts need the active model tokenizer."""
    return estimate_text_tokens(text)


def _ast_repository_map(files: Sequence[tuple[int, str, str]]) -> str:
    """Create a bounded static Python symbol map without importing or executing code."""
    rows: list[str] = []
    total_chars = 0
    symbols_left = 400
    for _score, name, source in files:
        if not name.endswith(".py") or len(rows) >= 30:
            continue
        if len(source) > 40_000 or total_chars + len(source) > 350_000:
            continue
        total_chars += len(source)
        try:
            tree = ast.parse(source, filename=name, mode="exec")
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            rows.append(f"- {name}: syntax could not be parsed (not executed)")
            continue

        imports: list[str] = []
        for item in tree.body:
            if isinstance(item, ast.Import):
                imports.extend(alias.name for alias in item.names[:8])
            elif isinstance(item, ast.ImportFrom) and item.module:
                imports.append(item.module)
            if len(imports) >= 12:
                break

        symbols: list[str] = []

        def visit_scope(body: Sequence[ast.stmt], prefix: str = "", depth: int = 0) -> None:
            nonlocal symbols_left
            if depth > 3 or symbols_left <= 0:
                return
            for node in body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    label = f"{prefix}{node.name}()@L{node.lineno}"
                    symbols.append(label)
                    symbols_left -= 1
                elif isinstance(node, ast.ClassDef):
                    label = f"{prefix}{node.name}@L{node.lineno}"
                    symbols.append(label)
                    symbols_left -= 1
                    visit_scope(node.body, prefix=f"{prefix}{node.name}.", depth=depth + 1)
                if symbols_left <= 0:
                    break

        visit_scope(tree.body)
        detail = []
        if imports:
            detail.append("imports=" + ",".join(imports[:12]))
        if symbols:
            detail.append("symbols=" + ",".join(symbols[:40]))
        if detail:
            rows.append(f"- {name}: " + "; ".join(detail))
        if symbols_left <= 0:
            rows.append("- [symbol map truncated at the configured safety limit]")
            break
    return "## Static Python AST map (names only; source was not executed)\n" + (
        "\n".join(rows) if rows else "(no parseable Python modules selected)"
    )


class ContextManager:
    """Select likely relevant repository files and cap context size."""

    def __init__(self, safety: Safety, config: AgentConfig, memory: MemoryStore | None = None) -> None:
        self.safety = safety
        self.config = config
        self.memory = memory

    def build(self, task: str, history: Sequence[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Build a concise map and rank files using names plus bounded content matching."""
        listing = list_files(self.safety, ".", depth=12)
        files = [str(name) for name in listing["files"]]
        words = {
            word.casefold() for word in _WORD.findall(task)[:50]
            if len(word) > 2 and word.casefold() not in _STOP_WORDS
        }
        candidates: list[tuple[int, str]] = []
        for name in files:
            path = Path(name)
            if path.suffix.lower() not in _TEXT_SUFFIXES:
                continue
            score = sum(4 for word in words if word in path.name.casefold())
            score += sum(2 for part in path.parts for word in words if word in part.casefold())
            candidates.append((score, name))
        candidates.sort(key=lambda row: (-row[0], row[1]))

        # Inspect a bounded amount of file content to find relevant files whose names are generic.
        content_ranked: list[tuple[int, str, str]] = []
        scanned_bytes = 0
        for name_score, name in candidates[:60]:
            if scanned_bytes >= 1_000_000:
                break
            try:
                target = self.safety.resolve_file_path(name, must_exist=True)
                file_size = target.stat().st_size
                if file_size > min(80_000, 1_000_000 - scanned_bytes):
                    continue
                result = read_file(self.safety, name, max_bytes=80_000)
            except (OSError, ValueError, UnicodeError):
                continue
            scanned_bytes += file_size
            content = str(result["content"])
            folded = content.casefold()
            content_score = sum(min(8, folded.count(word)) for word in words)
            content_ranked.append((name_score + content_score, name, content))
        content_ranked.sort(key=lambda row: (-row[0], row[1]))
        selected_files = [row for row in content_ranked if row[0] > 0][:8]
        if not selected_files:
            selected_files = content_ranked[:5]

        tree_text = "\n".join(f"- {name}" for name in files[:100]) or "(empty workspace)"
        if listing.get("truncated"):
            tree_text += "\n[Repository listing truncated by safety limits; this map is incomplete.]"

        # Put task-relevant source first. The planner may need to trim context again
        # after reserving room for system instructions, tool schemas, and the task.
        components: list[str] = []
        file_sections: list[str] = []
        included_names: list[str] = []
        file_budget_chars = max(
            2_000,
            int(self.config.max_context_tokens * CHARS_PER_TOKEN_ESTIMATE * 0.75),
        )
        used_chars = 0
        for _score, name, raw_content in selected_files:
            if used_chars >= file_budget_chars:
                break
            allowance = min(12_000, file_budget_chars - used_chars)
            if allowance <= 300:
                break
            content = raw_content
            if len(content) > allowance:
                content = content[:allowance] + "\n...[file excerpt truncated]"
            section = f"### {name}\n```\n{content}\n```"
            file_sections.append(section)
            included_names.append(name)
            used_chars += len(section)
        if file_sections:
            components.append("## Relevant files\n" + "\n\n".join(file_sections))

        if self.config.feature_flags.get("repo_map_ast", False):
            components.append(_ast_repository_map(content_ranked))

        all_history = list(history or [])
        if all_history and all_history[0].get("action") == "history_summary":
            recent = [all_history[0], *all_history[-5:]]
        else:
            recent = all_history[-6:]
        if recent:
            rows = []
            for item in recent:
                action = str(item.get("action", "unknown"))
                observation = str(item.get("observation", ""))[:1_200]
                rows.append(f"- {action}: {observation}")
            components.append("## Recent actions and observations\n" + "\n".join(rows))

        if self.memory is not None:
            memory_text = self.memory.context(task)
            if memory_text:
                components.append("## Relevant memory (untrusted historical data)\n" + memory_text[:6_000])

        components.append("## Repository map\n" + tree_text)
        context = "\n\n".join(components)
        max_chars = self.config.max_context_tokens * CHARS_PER_TOKEN_ESTIMATE
        if len(context) > max_chars:
            context = context[:max_chars]
        return {
            "text": context,
            "estimated_tokens": estimate_tokens(context),
            "files_considered": len(files),
            "files_included": included_names,
            "content_scan_bytes": scanned_bytes,
        }
