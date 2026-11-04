import os
import re
import shutil
import signal
import subprocess
import time
from typing import Tuple

from .models import ResourceLimits


def is_docker_available() -> bool:
    """Check if Docker daemon is reachable on the host."""
    if shutil.which("docker") is None:
        return False
    try:
        res = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        return res.returncode == 0
    except Exception:
        return False


def _apply_unified_diff_python(workspace_dir: str, patch_content: str) -> Tuple[bool, str]:
    """Pure-Python fallback unified diff applier for environments without GNU patch/git."""
    file_blocks = re.split(r"(?=^--- )", patch_content.strip(), flags=re.MULTILINE)
    for block in file_blocks:
        if not block.strip():
            continue
        lines = block.splitlines(keepends=True)
        if len(lines) < 3 or not lines[0].startswith("--- ") or not lines[1].startswith("+++ "):
            return False, "Invalid unified diff header"
        target_rel = lines[1][4:].strip().split("\t")[0]
        if target_rel.startswith("b/"):
            target_rel = target_rel[2:]
        target_path = os.path.join(workspace_dir, os.path.normpath(target_rel))
        if not os.path.exists(target_path):
            return False, f"Target file not found: {target_rel}"

        with open(target_path, "r", encoding="utf-8") as f:
            orig_lines = f.readlines()

        result_lines = []
        orig_idx = 0
        i = 2
        hunk_re = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
        while i < len(lines):
            m = hunk_re.match(lines[i])
            if not m:
                return False, f"Malformed hunk header: {lines[i]}"
            start_old = int(m.group(1))
            target_orig_idx = max(0, start_old - 1)
            if target_orig_idx < orig_idx or target_orig_idx > len(orig_lines):
                return False, "Hunk line offset out of bounds"
            result_lines.extend(orig_lines[orig_idx:target_orig_idx])
            orig_idx = target_orig_idx
            i += 1
            while i < len(lines) and not lines[i].startswith("@@ "):
                hline = lines[i]
                if hline.startswith(" "):
                    if orig_idx >= len(orig_lines) or orig_lines[orig_idx].rstrip("\r\n") != hline[1:].rstrip("\r\n"):
                        return False, f"Context mismatch at line {orig_idx + 1}"
                    result_lines.append(orig_lines[orig_idx])
                    orig_idx += 1
                elif hline.startswith("-"):
                    if orig_idx >= len(orig_lines) or orig_lines[orig_idx].rstrip("\r\n") != hline[1:].rstrip("\r\n"):
                        return False, f"Deletion mismatch at line {orig_idx + 1}"
                    orig_idx += 1
                elif hline.startswith("+"):
                    result_lines.append(hline[1:])
                elif hline.startswith("\\ No newline"):
                    pass
                i += 1
        result_lines.extend(orig_lines[orig_idx:])
        with open(target_path, "w", encoding="utf-8") as f:
            f.writelines(result_lines)
    return True, "Patch applied cleanly (python fallback)"


def apply_patch(workspace_dir: str, patch_content: str) -> Tuple[bool, str]:
    """Apply a unified diff patch inside the isolated workspace."""
    if not patch_content.strip():
        return True, "Empty patch (baseline run)"

    if shutil.which("patch") is not None:
        patch_file = os.path.join(workspace_dir, ".candidate.patch")
        try:
            with open(patch_file, "w", encoding="utf-8") as f:
                f.write(patch_content)

            res = subprocess.run(
                ["patch", "-p1", "--batch", "--forward", "-i", ".candidate.patch"],
                cwd=workspace_dir,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode != 0:
                return False, f"Patch failed to apply cleanly:\n{res.stdout}\n{res.stderr}"
            return True, "Patch applied cleanly"
        finally:
            if os.path.exists(patch_file):
                os.remove(patch_file)

    return _apply_unified_diff_python(workspace_dir, patch_content)


def run_in_local_sandbox(
    workspace_dir: str, command: str, limits: ResourceLimits
) -> Tuple[int, str, str, bool, int]:
    """
    Execute test command in an isolated temp directory with process-group
    kill on hard timeout so runaway child loops cannot orphan.
    """
    start = time.perf_counter()
    timed_out = False

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = workspace_dir

    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=workspace_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        preexec_fn=os.setsid if os.name != "nt" else None,
    )

    try:
        stdout, stderr = proc.communicate(timeout=limits.timeout_sec)
        exit_code = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name != "nt":
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            proc.kill()
        stdout, stderr = proc.communicate()
        exit_code = 137

    duration_ms = int((time.perf_counter() - start) * 1000)
    return exit_code, stdout, stderr, timed_out, duration_ms


def run_in_docker_sandbox(
    workspace_dir: str,
    command: str,
    limits: ResourceLimits,
    image: str = "agent-eval-sandbox:latest",
) -> Tuple[int, str, str, bool, int]:
    """
    Execute test command inside an ephemeral Docker container with:
    - Network completely disabled (--network none)
    - Hard CPU and memory cgroup caps
    - Automatic container removal (--rm)
    """
    check_img = subprocess.run(
        ["docker", "image", "inspect", image],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if check_img.returncode != 0:
        image = "python:3.11-slim"

    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--memory",
        f"{limits.memory_mb}m",
        "--memory-swap",
        f"{limits.memory_mb}m",
        "--cpus",
        str(limits.cpu_quota),
        "-v",
        f"{os.path.abspath(workspace_dir)}:/workspace",
        "-w",
        "/workspace",
        image,
        "sh",
        "-c",
        command,
    ]

    start = time.perf_counter()
    timed_out = False
    try:
        res = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=limits.timeout_sec + 5,
        )
        exit_code = res.returncode
        stdout, stderr = res.stdout, res.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 137
        stdout = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = (exc.stderr or b"").decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")

    duration_ms = int((time.perf_counter() - start) * 1000)
    return exit_code, stdout, stderr, timed_out, duration_ms
