# Target routing: choosing the convergence target and its native landing spot

Picking the right target matters as much as picking the right tier
(ARCHITECTURE.md section 6). Read this after classifying tier, before compiling.

## 1. Routing by trigger shape

| Trigger shape | Target | Native landing spot |
|---|---|---|
| "agent keeps doing X wrong" (constraint) | `lint_rule` / `hook` / `pre_commit` / `ci_check` | project linter config, pre-commit config, CI config |
| "agent keeps producing the same artifact" (repeated generation) | `slash_command` / `template` | `.claude/commands/`, project template directory |
| "agent keeps doing the same tool dance" (repeated external operation) | `mcp_tool` / `subagent` | project MCP config, `.claude/agents/` |
| uncheckable preference (Tier C) | none | CLAUDE.md (declared: keep as-is; mined: append after confirmation) |

Rules of thumb:

- A **constraint** wants the check as close to the violation as possible:
  lint rule if a linter can see it, hook if it needs to run on agent actions,
  pre-commit if it guards human commits too.
- A **repeated artifact** is not a constraint — do not force it into lint.
  A slash command or template removes the friction instead of policing it.
- A **repeated operation sequence** wants automation (subagent/command), not
  enforcement.

## 2. Enforcement layers for constraint targets (section 5.6)

Layer every compiled constraint into what the project actually has, checking
`detect_stack.py` output (`hook_layers`):

1. **Agent hooks — the primary wall.** The threat model is the agent itself;
   the nearest deterministic gate is the harness hook. Wire `block`-severity
   checks so a violating edit fails loudly in the loop:
   - `PostToolUse` (matcher `Edit|Write`): run the relevant check on the
     edited file, feed errors back.
   - `PreToolUse`: intercept known-bad actions before they run (e.g. a
     forbidden command).
   - `Stop`: run the full check set; block turn completion on failure.
2. **pre-commit — the second layer.** Catches human edits and agent leaks.
   Mitigate `--no-verify` bypass: deny `git commit --no-verify` at the
   permission layer where the host supports it.
3. **CI — optional bonus layer.** Local layers are the complete defense; no CI
   is normal, never build CI for the project. If CI already exists, wire the
   check in: `block` fails the run, `warn` only reports.
4. **Failure re-prompt.** On `block` failure, re-prompt the agent with the
   failing output plus the rule's own human-language message.

## 3. Host binding for agent hooks

The hook mechanism is a **binding** (adapt per project host), the check
command is **logic** (reuse):

| Host | Hook config location |
|---|---|
| Claude Code | `.claude/settings.json` (`hooks` key) |
| other hosts (Cursor, Codex, ...) | that host's equivalent project config |

Detect the host from what the project already has (`.claude/` directory,
`.cursor/`, etc.). If several are present, wire the one(s) actually in use.
Copyable Claude Code snippets: `assets/patterns/hooks/`.

Note: writing "remember to run the check" into CLAUDE.md is a prompt, not
enforcement — that is exactly the access/compliance gap this skill exists to
close. Never count it as an enforcement layer.

## 4. Landing spots per target

- `lint_rule` — the project's live linter config (`eslint.config.js`,
  `pyproject.toml [tool.ruff]`, ...). Custom rule implementations follow the
  project convention if one exists (e.g. `eslint-rules/`); tests go to the
  project's test location.
- `hook` — host hook config (table above) + the check script it invokes
  (project scripts directory or inline command).
- `pre_commit` — `.pre-commit-config.yaml` / husky / lefthook, whichever the
  project uses; do not introduce a new framework without asking.
- `ci_check` — existing CI workflow files only.
- `slash_command` — `.claude/commands/<name>.md` (template:
  `assets/patterns/slash-command/`).
- `template` — the project's existing template/scaffold directory if any,
  else alongside what it templates.
- `mcp_tool` — the project's MCP config (e.g. `.mcp.json`).
- `subagent` — `.claude/agents/<name>.md` (template: `assets/patterns/subagent/`).

Never create a prompt-to-code-specific directory. If no native convention
exists for something, create it at the conventional place for that ecosystem.

## 5. Provenance

Write WHY into the native carriers, nothing else: rule message says what it
enforces in human language; a comment above the rule (or the commit message
the human will write) records which correction/sessions it came from. Session
references come from intake `refs`.
