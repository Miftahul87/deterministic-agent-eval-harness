# Deterministic AI Agent Evaluation & Sandboxed Harness

A lightweight, reproducible evaluation harness for benchmarking AI coding agents on real-world software engineering tasks. Built to eliminate flaky test runs, prevent test-tampering, and enforce strict runtime resource isolation without relying on non-deterministic LLM-as-a-judge scoring.

```
+-------------------+     +-----------------------+     +----------------------------+
|   Benchmark Task  |     |  Sandboxed Container  |     | Deterministic Verification |
| - Broken Repo     | --> | - Network Disabled    | --> | - Anti-Tamper Diff Gate    |
| - Candidate Patch |     | - CPU / Memory Caps   |     | - Hard Timeout Process Kill|
| - Hidden Tests    |     | - Read-Only Mounts    |     | - Exit-Code & Pytest Gate  |
+-------------------+     +-----------------------+     +----------------------------+
                                                                       |
                                                                       v
                                                        +----------------------------+
                                                        |    Structured Artifacts    |
                                                        | - trajectories.json        |
                                                        | - execution_report.json    |
                                                        +----------------------------+
```

---

## Why This Exists

Evaluating autonomous coding agents breaks down when tests run directly on the host machine or rely on heuristic grading:
1. **Test Tampering:** Agents frequently modify unit tests instead of fixing source code to force a passing exit code.
2. **Runaway Loops & Resource Starvation:** Buggy patches introduce infinite loops or memory leaks that hang evaluation pipelines or trigger false timeouts across parallel workers.
3. **Non-Reproducible Environments:** Host-level dependency drift produces inconsistent pass/fail signals across runs.

This harness solves all three with **isolated execution**, **deterministic verification gates**, and **auditable trajectory artifacts**.

---

## Key Architectural Features

### 1. Deterministic Verification Gates (`harness/verifier.py`)
* **Zero LLM-as-a-Judge:** Every task resolves strictly via deterministic exit codes, test suite assertions, and structural diff checks.
* **Anti-Tampering Diff Guard:** Before running tests, the verifier inspects `git diff --name-only` (or file hashes). If a candidate patch touches protected `tests/` paths or configuration files, the run is immediately rejected with `STATUS: TAMPER_DETECTED`.
* **AST & Syntax Gate:** Validates that modified Python files parse cleanly into valid ASTs prior to test execution, failing fast on broken syntax.

### 2. Resource & Execution Control (`harness/sandbox.py`)
* **Containerized Isolation:** Executes candidate patches inside ephemeral Docker containers with `--network none`, non-root execution, and isolated filesystems.
* **Process-Tree & Timeout Management:** Enforces hard wall-clock timeouts (`timeout -k`) with process-group termination (`SIGKILL` on process group) so child processes spawned by infinite loops cannot orphan or stall the runner.
* **Cgroup Resource Caps:** Restricts CPU quota (`--cpus`) and RAM (`--memory`) per task container to prevent noisy-neighbor false timeouts.
* **Dual-Mode Execution:** Automatically uses Docker when available and falls back to an isolated temporary workspace with `ulimit`/process-group caps for local or restricted CI environments.

### 3. Auditable Trajectories & Artifacts (`artifacts/`)
Every evaluation run emits a machine-readable JSON artifact containing:
* `task_id` & `status` (`PASS`, `FAIL`, `TIMEOUT`, `TAMPER_DETECTED`, `PATCH_ERROR`)
* `duration_ms` & resource limits enforced
* `applied_diff` & modified file manifest
* Full `stdout` / `stderr` execution traces for debugging agent failure modes

---

## Repository Structure

```text
deterministic-agent-eval-harness/
├── harness/
│   ├── __init__.py
│   ├── models.py          # Typed dataclasses for Tasks, Caps, and Execution Artifacts
│   ├── sandbox.py         # Docker & isolated subprocess execution engine with resource caps
│   ├── verifier.py        # Deterministic verification gates (Anti-tamper, AST, Pytest)
│   └── runner.py          # CLI orchestrator & batch benchmark runner
├── tasks/
│   ├── task_001_rate_limiter/
│   │   ├── task.json      # Task prompt, timeout/memory caps, protected paths
│   │   ├── repo/          # Buggy source codebase snapshot
│   │   ├── tests/         # Ground-truth hidden verification suite
│   │   └── gold.patch     # Verified reference solution patch
│   └── task_002_cycle_detector/
│       ├── task.json
│       ├── repo/
│       ├── tests/
│       └── gold.patch
├── artifacts/             # Generated JSON trajectories & benchmark summaries
├── tests/                 # Unit tests for the harness itself
├── Dockerfile             # Base sandbox runtime image
├── Makefile               # One-command build, test, and benchmark workflows
├── DESIGN.md              # Engineering trade-offs, cap calibration & architecture notes
└── pyproject.toml
```

---

## Quickstart

### Prerequisites
* Python 3.10+
* Docker Engine / Docker Desktop *(optional — harness supports both Docker sandbox mode and local process-isolated mode)*

### 1. Run the Full Benchmark (Gold Patches vs. Unpatched Baseline)
```bash
make bench
```
This runs every task in `tasks/` first against the unpatched baseline (verifying that tests fail as expected) and then against `gold.patch` (verifying deterministic `PASS` gates), writing structured reports to `artifacts/benchmark_report.json`.

### 2. Evaluate a Single Agent Patch
```bash
python3 -m harness.runner \
  --task tasks/task_001_rate_limiter \
  --patch tasks/task_001_rate_limiter/gold.patch \
  --mode auto
```

### 3. Run Harness Self-Tests (Verifying Tamper Detection & Timeout Kills)
```bash
make test
```

---

## Sample Evaluation Artifact

```json
{
  "task_id": "task_001_rate_limiter",
  "status": "PASS",
  "sandbox_mode": "docker",
  "duration_ms": 412,
  "gates": {
    "patch_applied": true,
    "anti_tamper_passed": true,
    "ast_syntax_passed": true,
    "tests_passed": true
  },
  "modified_files": [
    "src/limiter.py"
  ],
  "exit_code": 0
}
```

---

## Engineering Trade-offs

For deep-dive notes on how timeout thresholds were calibrated to stop runaway loops without causing false timeouts on heavy test suites, see [`DESIGN.md`](DESIGN.md).
