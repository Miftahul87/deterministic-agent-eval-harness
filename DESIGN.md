# Architecture & Engineering Trade-offs

## 1. Why Deterministic Gates Over LLM-as-a-Judge
In agentic code generation, LLM judges introduce variance, latency, and vulnerability to plausible-looking but subtly broken code. This harness enforces a strict four-stage deterministic pipeline:
1. **Patch Application Gate:** Clean unified diff application (`git apply` / `patch -p1`) against an immutable base snapshot.
2. **Anti-Tampering Gate:** Diff path inspection blocks any modification to `tests/` or `task.json`. Agents cannot pass by deleting assertions.
3. **AST Validation Gate:** Parses all modified `.py` files with Python's `ast.parse` before executing code.
4. **Execution & Exit-Code Gate:** Runs `pytest` inside a network-disabled container and checks exact exit codes (`0` = pass).

## 2. Calibrating Resource Caps & Avoiding False Timeouts
A common failure in evaluation harnesses is setting static global timeouts:
* Too loose (e.g., 5 minutes): Infinite loops stall worker queues and waste compute.
* Too tight (e.g., 5 seconds): Legitimate compute-heavy tests trigger false timeouts under CPU contention.

**Solution Implemented:**
* **Per-Task Resource Manifests (`task.json`):** Each task declares explicit `timeout_sec`, `memory_mb`, and `cpu_quota` values calibrated to 3x the median `gold.patch` execution time.
* **Process-Group Kill (`os.killpg` / Docker `--stop-timeout`):** When a timeout triggers, the entire process tree is killed immediately via `SIGKILL`, preventing zombie child processes from holding file locks or CPU cycles.

## 3. State Isolation Between Runs
Every evaluation run clones the base task directory into an ephemeral workspace (or fresh container overlay) that is destroyed immediately after capturing `stdout`, `stderr`, and exit status. No state leaks across candidate patches.
