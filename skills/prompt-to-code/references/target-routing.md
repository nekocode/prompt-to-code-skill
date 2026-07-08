# Target routing: choosing the convergence target and its native landing spot

Picking the right target matters as much as picking the right tier
(ARCHITECTURE.md section 6). Read this after classifying tier, before compiling.

## 1. Routing by trigger shape

| Trigger shape | Target | Native landing spot |
|---|---|---|
| "agent keeps doing X wrong" (constraint) | `lint_rule` / `pre_commit` / `ci_check` | project linter config, pre-commit config, CI config |
| "agent keeps producing the same artifact" (repeated generation) | `slash_command` / `template` | `.claude/commands/`, project template directory |
| "agent keeps doing the same tool dance" (repeated external operation) | `mcp_tool` / `subagent` | project MCP config, `.claude/agents/` |
| uncheckable preference (Tier C) | none | CLAUDE.md (declared: keep as-is; mined: append after confirmation) |

Rules of thumb:

- A **constraint** wants the check as close to the violation as possible:
  a lint rule if a linter can see it, otherwise pre-commit — the primary
  wall, guarding human and agent commits alike.
- A **repeated artifact** is not a constraint — do not force it into lint.
  A slash command or template removes the friction instead of policing it.
- A **repeated operation sequence** wants automation (subagent/command), not
  enforcement.

## 2. Enforcement layers for constraint targets (section 5.6)

Layer every compiled constraint into what the project actually has, checking
`detect_stack.py` output (`hook_layers`):

1. **pre-commit — the primary wall.** git-native and host-agnostic, so it
   survives the skill (and any agent host) being uninstalled — the acid test
   this skill exists for. Wire `block`-severity checks as pre-commit entries;
   they run on `git commit` for humans and agents alike. It gates at the
   commit boundary, not per-edit — the deliberate trade for a wall that does
   not depend on a harness runtime. If the project has no pre-commit
   framework, introducing one is a dependency change: ask first, then tell the
   user to run `pre-commit install` once to activate it. Do not switch a
   project off a framework it already uses (husky, lefthook) — wire into that.
2. **CI — optional bonus layer.** pre-commit is the complete local defense; no
   CI is normal, never build CI for the project. If CI already exists, wire
   the check in: `block` fails the run, `warn` only reports.
3. **Failure re-prompt.** On `block` failure, surface the failing output plus
   the rule's own human-language message so the fix is obvious.

This skill does not write agent/harness hooks (Claude Code `PostToolUse`,
`Stop`, etc.): they are host-tied and depend on a runtime that may change or
disappear, which contradicts the acid test above. `detect_stack.py` still
reports any existing agent hooks so a re-run dedupes against them, but the
compiled wall is pre-commit.

Note: writing "remember to run the check" into CLAUDE.md is a prompt, not
enforcement — that is exactly the access/compliance gap this skill exists to
close. Never count it as an enforcement layer.

## 3. Landing spots per target

- `lint_rule` — the project's live linter config (`eslint.config.js`,
  `pyproject.toml [tool.ruff]`, ...). Custom rule implementations follow the
  project convention if one exists (e.g. `eslint-rules/`); tests go to the
  project's test location.
- `pre_commit` — `.pre-commit-config.yaml` / husky / lefthook, whichever the
  project uses. If the project uses none, pre-commit is the default to
  introduce, but that is a dependency change — ask first, then have the user
  run `pre-commit install` to activate it.
- `ci_check` — existing CI workflow files only.
- `slash_command` — `.claude/commands/<name>.md` (template:
  `assets/patterns/slash-command/`).
- `template` — the project's existing template/scaffold directory if any,
  else alongside what it templates.
- `mcp_tool` — the project's MCP config (e.g. `.mcp.json`).
- `subagent` — `.claude/agents/<name>.md` (template: `assets/patterns/subagent/`).

Never create a prompt-to-code-specific directory. If no native convention
exists for something, create it at the conventional place for that ecosystem.

## 4. Provenance

Write WHY into the native carriers, nothing else: rule message says what it
enforces in human language; a comment above the rule (or the commit message
the human will write) records which correction/sessions it came from. Session
references come from intake `refs`.
