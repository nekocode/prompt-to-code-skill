# Check patterns: per-backend templates for "rule + native test" pairs

Read this during compilation (pipeline stage 5.4), after tier and target are
decided. Every backend section answers the same four questions: when to use it,
what to read for dedupe/conflict, what to generate (pointing at the copyable
template in `assets/patterns/`), and how to wire + self-test.

Universal requirements for every generated check, regardless of backend:

- **Message names the rule in human language**: "Violation: <project rule>",
  never "this looks wrong". The message is what re-prompts the agent on failure.
- **Native test pair**: >=1 pass and >=1 fail case, in the project's own test
  form and location. A correction signal's "before" state is the fail case.
  The test doubles as the drift detector (ARCHITECTURE.md section 8).
- **Scope**: mandatory, narrowest supported by evidence.
- **Provenance comment**: which correction/sessions produced the rule.
- **Self-test before emitting**: run the generated test with the project's own
  command; if it fails, do not emit anything.

## Reliability ladder (section 5.4 step 2) — pick the highest rung that fits

1. **Reuse an existing rule** the project's linter already ships (configure it).
2. **Generate a new rule** in the project's native linter.
3. **Toolbelt** (ast-grep default; semgrep when dataflow/pattern-not is needed;
   gitleaks/detect-secrets for secrets; dependency-cruiser/import-linter for
   architecture edges). Introducing a NOT-yet-present toolbelt tool changes
   project dependencies — ask the user first. Already present → reuse, no ask.
4. **Project script** (committed, exit-code contract) for project-specific checks.
5. Nothing fits → the rule was Tier C all along; leave as prompt.

## ESLint (JS/TS native linter)

- **Reuse first**: many intents map to built-ins or common plugins:
  `no-console`, `no-restricted-imports`, `no-restricted-syntax` (an AST
  selector often replaces a whole custom rule), `max-lines`,
  `@typescript-eslint/no-explicit-any`. Configuring one of these is a config
  edit, not codegen.
- **Dedupe/conflict read**: `eslint.config.*` (flat) or `.eslintrc*` (legacy),
  including everything it imports; `detect_stack.py` reports which. A rule
  semantically covering the intent → skip. A human-set rule contradicting it
  (e.g. rule explicitly "off") → surface, never override.
- **Generate** (rung 2): custom rule as a local file (project convention
  directory, commonly `eslint-rules/`) + RuleTester pair.
  Templates: `assets/patterns/eslint/prefer-lodash-es.js`,
  `prefer-lodash-es.test.js`, wiring shape `flat-config-wiring.js`.
- **Wire**: add import + scoped config object into the existing flat config.
  Severity: `"error"` = block, `"warn"` = warn.
- **Self-test**: run the RuleTester file with the project's test runner (or
  `node <file>` — it executes standalone).

## Biome

- Custom rules are not supported — reuse built-ins via `biome.json`
  (`linter.rules.*`), scoped with `overrides`. If no built-in fits, drop to
  the toolbelt (rung 3); do not switch the project to ESLint on your own.
- Native test: golden pass/fail fixtures run via `npx biome lint` in a test
  script, same subprocess pattern as `assets/patterns/ruff/test_ruff_rule.py`.

## Ruff (Python native linter)

- **Reuse first**: Ruff has no plugin API — its huge built-in catalog IS the
  rung-2 story for Python. Map intent to a rule code (e.g. print → `T20`,
  asserts in prod → `S101`, line length → `E501`) and enable it.
- **Dedupe/conflict read**: `[tool.ruff]` in pyproject.toml or `ruff.toml`
  (`detect_stack.py` reports which); check `select`/`extend-select`/`ignore`.
  An intent listed in `ignore` is a human decision — surface, don't flip it.
- **Generate**: config snippet + per-file-ignores for scope.
  Template: `assets/patterns/ruff/pyproject-snippet.toml`.
- **Native test**: subprocess golden test running ruff with the project config.
  Template: `assets/patterns/ruff/test_ruff_rule.py`.
- No Ruff rule expresses it → ast-grep (Python is supported) or project script.
- flake8-only projects: same approach via plugin selection in `.flake8`.

## Clippy (Rust) / golangci-lint, go vet (Go)

- Reuse-only backends in practice: enable/configure existing lints
  (`[lints.clippy]` in Cargo.toml, `.golangci.yml` linter settings).
- Native test: a fixture crate/package test asserting the lint fires is often
  overkill; prefer a golden subprocess test mirroring the ruff template. If
  even that is disproportionate, the check itself running in hook/pre-commit
  is the guard — but then it has no drift detector, so note that in the report.
- Custom semantics → ast-grep (Rust/Go supported) or project script.

## ast-grep (toolbelt default for structural rules)

- **Use when**: structural/AST pattern across languages, or the native linter
  can't express it. Cross-language logic is written once, not per-linter.
- **Dedupe read**: `sgconfig.yml` ruleDirs and every rule file in them.
- **Generate**: rule YAML + test YAML pair.
  Templates: `assets/patterns/ast-grep/rules/no-console-log.yml`,
  `rule-tests/no-console-log-test.yml`, wiring `sgconfig.yml`.
- **Self-test**: `ast-grep test`. Wire `ast-grep scan` into hooks/pre-commit.

## semgrep (toolbelt, escalation from ast-grep)

- **Use when**: the check needs `pattern-not`, metavariable comparison, or
  taint/dataflow — beyond ast-grep's pattern matching.
- **Generate**: rule YAML + annotated test file (same basename, `# ruleid:` /
  `# ok:` comments). Templates: `assets/patterns/semgrep/`.
- **Self-test**: `semgrep --test <rules-dir>`.

## gitleaks / detect-secrets (toolbelt, secrets)

- **Use when**: "no secrets/keys/tokens in code" style rules.
- **Generate**: config extending defaults with project-specific shapes +
  subprocess golden test. Templates: `assets/patterns/gitleaks/`.
- **Fixture safety**: build secret-shaped fixtures at runtime by concatenation;
  a literal would trip scanners and `emit.py` refuses it.

## dependency-cruiser (JS/TS) / import-linter (Python) — architecture edges

- **Use when**: "layer X must not import layer Y", dependency cycles.
- **Generate**: a `forbidden` rule (dependency-cruiser config) or a contract
  (`[tool.importlinter]`), message naming the boundary; golden subprocess test
  with a violating fixture, same pattern as the gitleaks template.

## Project script (rung 4)

- **Use when**: project-specific invariants no generic tool expresses
  ("generated OpenAPI must match the committed one").
- **Generate**: script with exit-code contract + golden test pair.
  Templates: `assets/patterns/project-script/check_example.py`,
  `test_check_example.py`.

## Wiring into enforcement layers

- **Agent hooks** (primary wall): merge the snippet's `hooks` key into the
  host hook config via `emit.py` `json_merge` — never replace the file.
  Claude Code snippet: `assets/patterns/hooks/claude-settings-hooks.json`
  (PostToolUse per-edit check, PreToolUse bypass guard, Stop full check).
  Adapt matchers and commands to the compiled rules; a hook exiting 2 feeds
  its stderr back to the agent and blocks, exit 0 passes. Give every hook a
  `timeout` (a hung check must not wedge the user's session) and a
  `statusMessage` naming what runs. Other hosts keep their own equivalent
  config — the mechanism is binding, the command is logic.
- **pre-commit** (second layer): merge entries into the project's existing
  framework. Snippet: `assets/patterns/hooks/pre-commit-entries.yaml`.
- **CI** (only if it already exists): add the check command to the existing
  workflow; `block` fails the run, `warn` reports.

## Non-constraint targets

- Slash command: `assets/patterns/slash-command/command-template.md`.
- Subagent: `assets/patterns/subagent/agent-template.md`.
- Both land in `.claude/` (or host equivalent); no test pair required — they
  are prompts by nature, reviewed as diffs like everything else.
