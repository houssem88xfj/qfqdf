# Oikentic Agent Architecture

## Runtime flow

```text
User task
   |
   v
CLI / AgentLoop
   |
   +--> ContextManager ----> bounded workspace map + static Python AST symbols + relevant excerpts + ranked memory
   |
   v
Planner <------------------> OpenAICompatibleClient (local Ollama by default)
   |                           JSON response: thought/action/arguments/done
   | (optional per-action human review; deny/missing reviewer stops execution)
   v
ToolRegistry
   |
   v
Safety
   |-- path containment and sensitive-path checks
   |-- command parsing, allowlist, approval gate
   |-- trusted executable resolution
   |-- timeout and bounded process output
   v
Executor: exactly one registered tool per cycle
   |
   v
Observation + JSONLLogger + MemoryStore
   |
   +-----------------------> Planner (reflect and choose next action)
   |
   v
finish(summary) or stop condition
```

## Core loop

1. **Plan:** the planner receives the task, current repository context, available tool JSON schemas,
   and recent observations. It must return one strict JSON action.
2. **Act:** the loop validates the action against the registry. The registry validates argument types
   and supported schema constraints before dispatch.
3. **Observe:** the tool returns structured data including exit code, stdout/stderr, or file results.
   Tool failures become observations; safety denials stop the run.
4. **Reflect:** the planner receives bounded recent history and updated repository context.
5. **Repeat:** stop on `finish`, planning/safety failure, repeated identical actions, or `max_steps`.

Malformed model JSON is retried once with a correction request. No model-provided Python is passed
to `exec`, `eval`, or `shell=True`.

## Tool registry

The registry owns the callable mapping and its JSON schema descriptions. Tools currently cover:

- Files: `list_files`, `read_file`, `write_file`, `apply_patch`
- Search and execution: `search_code`, `run_command`, `run_tests`
- Git: `git_status`, `git_diff`, `git_commit`
- Completion: `finish`

`apply_patch` defaults to dry-run and binds approval to the exact diff and source revision. Git commit
only uses already-staged files and asks approval for a reviewable staged snapshot.

## Context enrichment

- The repository listing and selected file excerpts are bounded by file-count, byte, and context budgets.
- The AST index parses Python syntax trees without importing or executing project code. It emits only
  module imports and class/function names, with fixed file, byte, and symbol limits.
- Project memory ranks recent bounded summaries against task keywords. Memory text is treated as
  untrusted data and is disabled by default.
- Built-in task templates improve task framing but do not add tools or bypass policy.

## Human review

When `multi_step_plan_review` is enabled, the loop asks the configured reviewer to approve every
selected tool action, including `finish`, before dispatch. A missing reviewer or any response other
than an exact approval stops the run before the action is called. The CLI's review preview is capped;
oversized previews are denied rather than truncated.

## Local data

- Run logs: `.oikentic/logs/*.jsonl`
- Optional project memory: `.oikentic/memory.json` (disabled by default)
- Model weights: managed by Ollama, never bundled by this package

## Deliberately excluded

Offline license verification is not included. It is not represented by a non-functional feature flag;
a future implementation needs an owner-controlled signing key lifecycle and a published verification key.
