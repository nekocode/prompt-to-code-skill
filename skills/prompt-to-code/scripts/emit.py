"""Write compiled enforcement into the project's native locations (ARCHITECTURE.md section 5.5).

The agent decides WHAT to write (rule code, native test, wiring); this script
performs the writes deterministically and enforces the guardrails that must
never depend on model behavior:

- never write outside the project root, under .git/ (bypasses the reviewable
  working-tree diff), or into a .prompt-to-code/ directory (stateless invariant);
- never silently overwrite an existing file (conflicts must surface);
- never write content that still contains a secret (section 10);
- never write a .json file that does not parse, and never append to one
  (json_merge is the only JSON mutation);
- never touch git — artifacts appear as a working-tree diff for review;
- when the manifest opts in with a "contract", refuse the whole batch (write
  nothing) unless every rule op ships a paired native test and a scope — the
  skill's own invariants (section 14), enforced instead of merely remembered.

Input is a JSON manifest (file or stdin) with a list of operations:

    {"operations": [
      {"op": "write",      "path": "...", "content": "...", "if_exists": "error|skip|replace",
                           "role": "rule|test|wiring", "scope": "<glob>"},
      {"op": "append",     "path": "...", "content": "..."},
      {"op": "json_merge", "path": "...", "value": {...}}
    ], "contract": {}}

- write: create a new file. "replace" must be explicit — the agent only uses
  it after surfacing the conflict per section 5.4 step 1.
- append: create-or-append; skipped when the exact content is already present,
  which is what makes re-runs safe without a ledger (section 8).
- json_merge: deep-merge into a JSON config (a linter config block, etc.).
  Dictionaries merge recursively, lists append missing items, equal scalars
  are kept; a differing scalar is a conflict and fails the operation.
- role/scope: optional per-op metadata. Handlers ignore them; the contract
  check (opt-in via the top-level "contract" key) reads them.

Output (stdout, JSON): a report listing the outcome of every operation.
Exit code 1 if any operation failed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from redact import contains_secret


class OperationError(Exception):
    """Raised for any per-operation failure; message is shown in the report."""


# Directories emit must never write into: .git contents bypass the working-tree
# diff (nothing left to review), and a .prompt-to-code directory would violate
# the stateless-skill invariant (ARCHITECTURE.md section 14).
_FORBIDDEN_DIRECTORIES = {".git", ".prompt-to-code"}


def _resolve_inside_project(project_root: Path, relative_path: str) -> Path:
    """Resolve a manifest path and refuse anything outside the project root."""
    if Path(relative_path).is_absolute():
        raise OperationError(f"absolute paths are not allowed: {relative_path}")
    target = (project_root / relative_path).resolve()
    if not target.is_relative_to(project_root.resolve()):
        raise OperationError(f"path escapes the project root: {relative_path}")
    forbidden = _FORBIDDEN_DIRECTORIES.intersection(
        target.relative_to(project_root.resolve()).parts
    )
    if forbidden:
        raise OperationError(
            f"refusing to write under {sorted(forbidden)[0]}/: artifacts must appear"
            " in the working-tree diff, and the skill owns no directory"
        )
    return target


def _guard_content(content: str, relative_path: str) -> None:
    if contains_secret(content):
        raise OperationError(f"refusing to write {relative_path}: content matches a secret pattern")


def _validated_target_and_content(project_root: Path, operation: dict) -> tuple[Path, str]:
    """Shared write/append prologue: path confinement plus secret guard."""
    target = _resolve_inside_project(project_root, operation["path"])
    content = operation["content"]
    _guard_content(content, operation["path"])
    return target, content


def _apply_write(project_root: Path, operation: dict) -> str:
    target, content = _validated_target_and_content(project_root, operation)
    if target.suffix == ".json":
        # A generated config that does not parse enforces nothing.
        try:
            json.loads(content)
        except json.JSONDecodeError as error:
            raise OperationError(
                f"{operation['path']}: content is not valid JSON: {error}"
            ) from error
    if_exists = operation.get("if_exists", "error")
    if target.exists():
        if if_exists == "skip":
            return "skipped: already exists"
        if if_exists == "replace":
            target.write_text(content)
            return "replaced"
        raise OperationError(
            f"{operation['path']} already exists; surface the conflict instead of overwriting"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    return "written"


def _apply_append(project_root: Path, operation: dict) -> str:
    target, content = _validated_target_and_content(project_root, operation)
    if target.suffix == ".json":
        raise OperationError(f"{operation['path']}: appending corrupts JSON; use json_merge")
    normalized = content if content.endswith("\n") else content + "\n"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(normalized)
        return "written"
    existing = target.read_text(errors="replace")
    if content.strip() and content.strip() in existing:
        return "skipped: content already present"
    separator = "" if existing.endswith("\n") or not existing else "\n"
    target.write_text(existing + separator + normalized)
    return "appended"


def _merge_values(existing: object, incoming: object, path: str, conflicts: list[str]) -> object:
    if isinstance(existing, dict) and isinstance(incoming, dict):
        merged = dict(existing)
        for key, value in incoming.items():
            if key in merged:
                merged[key] = _merge_values(merged[key], value, f"{path}.{key}", conflicts)
            else:
                merged[key] = value
        return merged
    if isinstance(existing, list) and isinstance(incoming, list):
        merged_list = list(existing)
        merged_list.extend(item for item in incoming if item not in existing)
        return merged_list
    if existing == incoming:
        return existing
    # Differing scalars (or mismatched shapes) are a human decision, never
    # silently overwritten (ARCHITECTURE.md section 14).
    conflicts.append(path)
    return existing


def _apply_json_merge(project_root: Path, operation: dict) -> str:
    relative_path = operation["path"]
    target = _resolve_inside_project(project_root, relative_path)
    incoming = operation["value"]
    if not isinstance(incoming, dict):
        raise OperationError(f"json_merge value must be an object: {relative_path}")
    _guard_content(json.dumps(incoming), relative_path)
    if target.exists():
        try:
            existing = json.loads(target.read_text(errors="replace"))
        except json.JSONDecodeError as error:
            raise OperationError(f"{relative_path} is not valid JSON: {error}") from error
        if not isinstance(existing, dict):
            raise OperationError(f"{relative_path} top level is not a JSON object")
    else:
        existing = {}
    conflicts: list[str] = []
    merged = _merge_values(existing, incoming, "$", conflicts)
    if conflicts:
        raise OperationError(
            f"{relative_path} has conflicting values at {', '.join(conflicts)}; "
            "surface to the user instead of overwriting"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return "merged"


_OPERATION_HANDLERS = {
    "write": _apply_write,
    "append": _apply_append,
    "json_merge": _apply_json_merge,
}


def _check_contract(operations: list[dict]) -> list[str]:
    """Product-contract checks for compiled rules, enforced only when the
    manifest opts in via a top-level "contract" key. Each rule op (role="rule")
    must ship a paired native test (some op with role="test") and a non-empty
    scope. This makes the skill's own "no check without its test" and "missing
    scope = compile error" invariants (section 14) a wall, not a prompt promise.
    """
    violations: list[str] = []
    rules = [op for op in operations if op.get("role") == "rule"]
    if rules and not any(op.get("role") == "test" for op in operations):
        violations.append("a rule is emitted without a paired native test (no op with role='test')")
    for op in rules:
        scope = op.get("scope")
        if not (isinstance(scope, str) and scope.strip()):
            violations.append(
                f"rule {op.get('path')!r} has no scope (missing scope = compile error)"
            )
    return violations


def apply_manifest(project_root: Path, manifest: dict, dry_run: bool) -> dict:
    results = []
    failed = False
    operations = manifest.get("operations")
    if not isinstance(operations, list):
        raise SystemExit("error: manifest must contain an 'operations' list")
    # Opt-in product contract: a violation fails the whole batch atomically, so
    # a broken compile never lands half a wall (a rule without its test/scope).
    if manifest.get("contract") is not None:
        contract_violations = _check_contract(operations)
        if contract_violations:
            return {
                "results": [
                    {"op": "contract", "path": None, "result": f"error: {violation}"}
                    for violation in contract_violations
                ],
                "failed": True,
            }
    for operation in operations:
        record = {"op": operation.get("op"), "path": operation.get("path")}
        handler = _OPERATION_HANDLERS.get(operation.get("op", ""))
        try:
            if handler is None:
                raise OperationError(f"unknown operation: {operation.get('op')!r}")
            if dry_run:
                # Still validate path safety and secret guard, just skip writes.
                _resolve_inside_project(project_root, operation.get("path", ""))
                if "content" in operation:
                    _guard_content(operation["content"], operation.get("path", ""))
                record["result"] = "dry-run: validated"
            else:
                record["result"] = handler(project_root, operation)
        except OperationError as error:
            record["result"] = f"error: {error}"
            failed = True
        results.append(record)
    return {"results": results, "failed": failed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".", help="project root to write into")
    parser.add_argument(
        "--manifest", default="-", help="manifest JSON file, or '-' to read from stdin"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="validate operations without writing"
    )
    args = parser.parse_args(argv)

    project_root = Path(args.project)
    if not project_root.is_dir():
        print(f"error: project root not found: {project_root}", file=sys.stderr)
        return 1

    raw = sys.stdin.read() if args.manifest == "-" else Path(args.manifest).read_text()
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as error:
        print(f"error: manifest is not valid JSON: {error}", file=sys.stderr)
        return 1

    report = apply_manifest(project_root, manifest, args.dry_run)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
