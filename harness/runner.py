import argparse
import json
import os
import shutil
import sys
import tempfile
from typing import List, Optional

from .models import (
    EvalStatus,
    EvaluationArtifact,
    GateResults,
    ResourceLimits,
    TaskSpec,
)
from .sandbox import (
    apply_patch,
    is_docker_available,
    run_in_docker_sandbox,
    run_in_local_sandbox,
)
from .verifier import (
    check_anti_tamper,
    check_python_ast,
    extract_modified_files,
)


def load_task(task_dir: str) -> TaskSpec:
    meta_path = os.path.join(task_dir, "task.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    limits_data = data.get("limits", {})
    limits = ResourceLimits(
        timeout_sec=limits_data.get("timeout_sec", 15),
        memory_mb=limits_data.get("memory_mb", 256),
        cpu_quota=limits_data.get("cpu_quota", 1.0),
    )

    return TaskSpec(
        task_id=data["task_id"],
        description=data.get("description", ""),
        test_command=data.get("test_command", "pytest -q tests"),
        protected_paths=data.get("protected_paths", ["tests/"]),
        limits=limits,
    )


def evaluate_task(
    task_dir: str,
    patch_path: Optional[str] = None,
    mode: str = "auto",
) -> EvaluationArtifact:
    """
    Run full deterministic verification pipeline for a single task & candidate patch.
    """
    task = load_task(task_dir)
    gates = GateResults()

    patch_content = ""
    if patch_path:
        with open(patch_path, "r", encoding="utf-8") as f:
            patch_content = f.read()

    modified_files = extract_modified_files(patch_content)

    # Gate 1: Anti-Tamper Check (before touching filesystem)
    tamper_ok, tamper_msg = check_anti_tamper(modified_files, task.protected_paths)
    if not tamper_ok:
        return EvaluationArtifact(
            task_id=task.task_id,
            status=EvalStatus.TAMPER_DETECTED,
            sandbox_mode="none",
            duration_ms=0,
            exit_code=1,
            gates=gates,
            modified_files=modified_files,
            error_detail=tamper_msg,
        )
    gates.anti_tamper_passed = True

    use_docker = (mode == "docker") or (mode == "auto" and is_docker_available())
    sandbox_mode = "docker" if use_docker else "local_isolated"

    with tempfile.TemporaryDirectory(prefix=f"eval_{task.task_id}_") as tmp_dir:
        # Copy repo snapshot and ground-truth tests into ephemeral workspace
        repo_src = os.path.join(task_dir, "repo")
        tests_src = os.path.join(task_dir, "tests")

        for item in os.listdir(repo_src):
            s = os.path.join(repo_src, item)
            d = os.path.join(tmp_dir, item)
            if os.path.isdir(s):
                shutil.copytree(s, d)
            else:
                shutil.copy2(s, d)

        shutil.copytree(tests_src, os.path.join(tmp_dir, "tests"), dirs_exist_ok=True)

        # Gate 2: Apply Candidate Patch
        patched, patch_msg = apply_patch(tmp_dir, patch_content)
        if not patched:
            return EvaluationArtifact(
                task_id=task.task_id,
                status=EvalStatus.PATCH_ERROR,
                sandbox_mode=sandbox_mode,
                duration_ms=0,
                exit_code=1,
                gates=gates,
                modified_files=modified_files,
                error_detail=patch_msg,
            )
        gates.patch_applied = True

        # Gate 3: AST Syntax Verification
        ast_ok, ast_msg = check_python_ast(tmp_dir, modified_files)
        if not ast_ok:
            return EvaluationArtifact(
                task_id=task.task_id,
                status=EvalStatus.SYNTAX_ERROR,
                sandbox_mode=sandbox_mode,
                duration_ms=0,
                exit_code=1,
                gates=gates,
                modified_files=modified_files,
                error_detail=ast_msg,
            )
        gates.ast_syntax_passed = True

        # Gate 4: Sandboxed Test Execution
        if use_docker:
            exit_code, stdout, stderr, timed_out, duration_ms = run_in_docker_sandbox(
                tmp_dir, task.test_command, task.limits
            )
        else:
            exit_code, stdout, stderr, timed_out, duration_ms = run_in_local_sandbox(
                tmp_dir, task.test_command, task.limits
            )

        if timed_out:
            status = EvalStatus.TIMEOUT
        elif exit_code == 0:
            status = EvalStatus.PASS
            gates.tests_passed = True
        else:
            status = EvalStatus.FAIL

        return EvaluationArtifact(
            task_id=task.task_id,
            status=status,
            sandbox_mode=sandbox_mode,
            duration_ms=duration_ms,
            exit_code=exit_code,
            gates=gates,
            modified_files=modified_files,
            stdout=stdout,
            stderr=stderr,
        )


def run_benchmark_suite(tasks_root: str = "tasks", mode: str = "auto") -> List[dict]:
    results = []
    for entry in sorted(os.listdir(tasks_root)):
        task_dir = os.path.join(tasks_root, entry)
        if not os.path.isdir(task_dir) or not os.path.exists(os.path.join(task_dir, "task.json")):
            continue

        # 1. Verify unpatched baseline FAILS deterministically
        baseline_art = evaluate_task(task_dir, patch_path=None, mode=mode)
        baseline_dict = baseline_art.to_dict()
        baseline_dict["run_type"] = "baseline_unpatched"
        results.append(baseline_dict)

        # 2. Verify gold patch PASSES deterministically
        gold_patch = os.path.join(task_dir, "gold.patch")
        if os.path.exists(gold_patch):
            gold_art = evaluate_task(task_dir, patch_path=gold_patch, mode=mode)
            gold_dict = gold_art.to_dict()
            gold_dict["run_type"] = "gold_patch"
            results.append(gold_dict)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic AI Agent Evaluation Harness")
    parser.add_argument("--task", help="Path to single task directory")
    parser.add_argument("--patch", help="Path to unified diff patch file")
    parser.add_argument("--bench-all", action="store_true", help="Run all tasks in tasks/")
    parser.add_argument("--mode", choices=["auto", "docker", "local"], default="auto")
    parser.add_argument("--output", default="artifacts/latest_report.json")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)

    if args.bench_all:
        report = run_benchmark_suite(mode=args.mode)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

        print(f"Benchmark completed ({len(report)} runs). Report saved to {args.output}")
        for r in report:
            print(f"  [{r['run_type']:18}] {r['task_id']:25} -> {r['status']} ({r['duration_ms']}ms)")
        return

    if not args.task:
        parser.error("Either --task or --bench-all must be specified.")

    artifact = evaluate_task(args.task, patch_path=args.patch, mode=args.mode)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(artifact.to_dict(), f, indent=2)

    print(json.dumps(artifact.to_dict(), indent=2))
    sys.exit(0 if artifact.status == EvalStatus.PASS else 1)


if __name__ == "__main__":
    main()
