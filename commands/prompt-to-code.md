---
description: Compile governing prompts (CLAUDE.md, AGENTS.md, chat history) into deterministic enforcement — lint rules, pre-commit, slash commands — written into this project's native toolchain, each with a native test.
allowed-tools: Read, Grep, Glob, Bash, Task, AskUserQuestion
---

<!-- Write/Edit are deliberately absent from allowed-tools: every file lands
via scripts/emit.py, whose guardrails (root confinement, no silent overwrite,
secret refusal, JSON sanity) must not be bypassable by direct writes. -->

Run the prompt-to-code compile pipeline on the current project.

**First**, read `${CLAUDE_PLUGIN_ROOT}/skills/prompt-to-code/SKILL.md` and follow
its workflow end to end. Its invariants are non-negotiable regardless of the
arguments below.

## User arguments for this run

$ARGUMENTS

If arguments are empty, run the default path (declared rules from the current
project; still offer the opt-in history scan). If arguments are present, they
refine this run — typical shapes:

- extra rules to compile ("also enforce X") → run each through the text
  adapter so it crosses the same redaction boundary as every other signal,
  then treat it with the strongest signal strength (direct instruction):

  ```bash
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/prompt-to-code/scripts/intake.py" text "<rule text>"
  ```

- scope adjustments ("only Python", "skip history", "history only")
- target constraints ("as pre-commit only", "warn severity for everything")
