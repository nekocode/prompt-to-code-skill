# Taxonomy: signal detection and Tier A/B/C classification

Criteria the agent applies during signal detection (pipeline stage 5.2) and
classification (stage 5.3). Read this before judging any candidate.

## 1. Signal detection: is this worth compiling?

Keep a raw signal only if it is one of:

| Signal type | Definition | Example |
|---|---|---|
| `durable_preference` | A standing rule about how work should always be done | "always use pnpm", "tests live next to source" |
| `repeated_error` | The same mistake reported/corrected more than once | user pastes the same lint failure across sessions |
| `workflow_friction` | The same multi-step dance requested repeatedly | "again: bump version, update changelog, tag" |

Discard everything else: one-off task instructions ("rename this function"),
questions, statements about the current task only, pasted content with no
directive intent.

**Strength ordering: correction > repeated instruction > one-off instruction.**
A correction ("you did X, do Y instead") is the most valuable signal because it
carries a built-in failing example — use that example as the fail case of the
generated native test.

## 2. Tier definitions

Tier answers one question: **can this be checked deterministically without
re-solving the task?**

| Tier | Governs | Checked by | Determinism |
|---|---|---|---|
| **A** | Form/structure of output | native linter rule (regex/AST/schema) | full |
| **B** | Content requiring extraction | toolbelt (ast-grep/semgrep/gitleaks/...) or project script | partial |
| **C** | Irreducible semantics/judgment | nothing — stays a prompt | none |

## 3. Decision procedure

Ask in order; stop at the first "yes":

1. Can a regex, AST pattern, file-presence check, or schema decide a violation
   with near-zero false positives? → **Tier A**
2. Can a deterministic tool extract the relevant facts (matches, secrets,
   dependency edges) and decide from them, accepting a bounded false-positive
   surface? → **Tier B**
3. Would deciding a violation require understanding intent, quality, or
   context a tool cannot see? → **Tier C**

If you find yourself designing a clever proxy ("cohesion ≈ function length"),
stop: that is Tier C being faked as Tier A — the primary source of false
positives (ARCHITECTURE.md section 4). Leave it as prompt.

## 4. Worked judgment cases

| Rule text | Tier | Why |
|---|---|---|
| "use pnpm, not npm" | A | detectable: `package-lock.json` presence, `npm ` in scripts/hooks |
| "no `any` in TypeScript" | A | existing ESLint rule `@typescript-eslint/no-explicit-any` — reuse, rung 1 |
| "files must stay under 250 lines" | A | ESLint `max-lines` / Ruff-adjacent check; pure structure |
| "tests live next to source files" | A | file-layout check: glob + naming convention |
| "no secrets in code" | B | gitleaks/detect-secrets extraction; bounded false positives |
| "every TODO needs a ticket reference" | B | ast-grep/regex extraction of TODO + pattern for ticket id |
| "public API functions need doc comments" | B | AST extraction of exported symbols + doc presence |
| "domain layer must not import infrastructure" | B | dependency-cruiser / import-linter edge rules |
| "keep functions cohesive" | C | no deterministic definition of cohesion |
| "match the spirit of the existing style" | C | judgment over taste; any proxy lies |
| "don't over-engineer" | C | requires understanding intent |
| "prefer clarity over cleverness" | C | same |

## 5. Tier C handling

Tier C produces **nothing deterministic** — by definition it is the residue
that cannot be extracted. By origin:

- **Declared** Tier C (already in CLAUDE.md): leave untouched, in place.
- **Mined** Tier C (from history): collect, surface to the user, and only
  after explicit confirmation append as a NEW section to CLAUDE.md — never
  modify existing lines. Unconfirmed candidates appear only in the run report.

## 6. Sanity check (before compiling any A/B candidate)

Ask: "is this rule itself sound, or would I be freezing a bad habit or a
one-off?" Signals of unsound rules: contradicts wider ecosystem practice,
derived from a single ambiguous utterance, user later reversed it in history.
Fail → do not compile; leave as prompt and note it in the run report.

## 7. Severity (written into the generated rule, decided once)

- `block` (error): rule is plainly correct, false-positive surface is small,
  evidence is strong (a correction, or multiple repetitions).
- `warn`: intent is plausible but wording ambiguous, false positives likely,
  or evidence is a single weak mention.

Severity is just a value in generated code. Changing it later = editing code.

## 8. Scope (ApplicabilityCondition)

Derive the **narrowest scope the evidence supports** — an empty or missing
scope is a compile error (ARCHITECTURE.md section 14). Sources of scope:

- file globs mentioned or implied ("in src/", "test files")
- language ("in TypeScript" → `**/*.ts`, `**/*.tsx`)
- phase: pre_edit / post_edit / pre_commit / on_stop
- excludes: generated code, vendored directories, migrations

When evidence names no scope at all, scope to where the evidence occurred
(the language/directory of the files being discussed), not to the whole repo.
