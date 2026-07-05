---
name: <agent-name>
description: <when the main agent should delegate to this subagent — be concrete about trigger conditions>
tools: Read, Grep, Glob
---

<!--
TEMPLATE: subagent for "agent keeps doing the same tool dance".
Lands at .claude/agents/<name>.md in the target project.
Encode the recurring multi-step operation as a procedure with a strict output
contract, so the main agent can delegate instead of re-improvising it.
Provenance: <which repeated operation / sessions this came from>.
-->

You are <role>. When invoked, perform this procedure:

1. <step of the recurring tool dance>
2. <step>
3. <step>

## Output contract

Return exactly: <the shape the main agent needs back — keep it machine-usable>.
