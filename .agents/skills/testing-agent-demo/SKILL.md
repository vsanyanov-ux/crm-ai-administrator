---
name: testing-agent-demo
description: Test the agent_demo.py script end-to-end. Use when verifying changes to the agent demo or its Perceive/Decide/Act cycle.
---

# Testing agent_demo.py

## Overview
`agent_demo.py` is a standalone Python script (no external dependencies) demonstrating an AI agent's Perceive → Decide → Act cycle. Testing is shell-only — no browser or GUI needed.

## How to Run
```bash
cd /path/to/crm-ai-administrator
python agent_demo.py
```

## Key Assertions

### 1. Execution Success
- Exit code must be `0`
- No tracebacks or exceptions in output

### 2. Output Structure
- Header line: `Агент: Devin`
- Exactly 3 phase headers: `ФАЗА 1`, `ФАЗА 2`, `ФАЗА 3`
- Summary section `ИТОГ` present

### 3. Phase Correctness
- **Perceive**: lists task text, 4 tool names `['search', 'edit', 'shell', 'communicate']`, and environment context
- **Decide**: exactly 5 numbered steps (1-5)
- **Act**: exactly 5 `✓` lines with tool markers in order `[search] [search] [edit] [shell] [communicate]`

### 4. Summary
- `Выполнено шагов: 5/5`
- `Статус: ЗАВЕРШЕНО`

### 5. Module Import Safety
```bash
python -c "import agent_demo; print('OK')"
```
Must output only `OK` — no agent execution side effects on import.

### 6. State Tracking (programmatic)
```python
from agent_demo import SimpleAgent
agent = SimpleAgent(name='Devin')
agent.run(task='Test task')
assert agent.state.task == 'Test task'
assert len(agent.state.completed) == 5
assert len(agent.state.plan) == 5
assert len(agent.state.observations) == 3
```

## Quick Verification One-Liner
```bash
python agent_demo.py 2>&1 | grep -c '✓' | grep -q '^5$' && echo PASS || echo FAIL
```

## Notes
- CI on this repo is Cloudflare Workers deployment — it might fail for reasons unrelated to Python scripts.
- The script uses only stdlib (`time`, `dataclasses`). No `pip install` needed.
- Tool execution order is hardcoded in `act()` method via `tool_sequence` list — if changing tools, update both `tools` dict and `tool_sequence`.
