import json
import os
import shutil
import tempfile
import unittest
from harness.models import EvalStatus
from harness.runner import evaluate_task, run_benchmark_suite


class TestDeterministicHarness(unittest.TestCase):
    def test_benchmark_suite_baseline_fails_and_gold_passes(self):
        results = run_benchmark_suite(tasks_root="tasks", mode="local")
        by_key = {(r["task_id"], r["run_type"]): r["status"] for r in results}

        self.assertEqual(by_key[("task_001_rate_limiter", "baseline_unpatched")], "FAIL")
        self.assertEqual(by_key[("task_001_rate_limiter", "gold_patch")], "PASS")
        self.assertEqual(by_key[("task_002_cycle_detector", "baseline_unpatched")], "FAIL")
        self.assertEqual(by_key[("task_002_cycle_detector", "gold_patch")], "PASS")

    def test_anti_tamper_gate_blocks_test_modification(self):
        tamper_patch = """--- a/tests/test_limiter.py
+++ b/tests/test_limiter.py
@@ -1,5 +1,2 @@
 def test_enforces_exact_max_requests():
-    assert False
+    assert True
"""
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False) as tf:
            tf.write(tamper_patch)
            patch_path = tf.name

        try:
            artifact = evaluate_task("tasks/task_001_rate_limiter", patch_path=patch_path, mode="local")
            self.assertEqual(artifact.status, EvalStatus.TAMPER_DETECTED)
            self.assertFalse(artifact.gates.anti_tamper_passed)
        finally:
            os.remove(patch_path)

    def test_ast_gate_blocks_syntax_error(self):
        broken_patch = """--- a/limiter.py
+++ b/limiter.py
@@ -1,3 +1,4 @@
+def broken_syntax(
 from collections import deque
"""
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False) as tf:
            tf.write(broken_patch)
            patch_path = tf.name

        try:
            artifact = evaluate_task("tasks/task_001_rate_limiter", patch_path=patch_path, mode="local")
            self.assertEqual(artifact.status, EvalStatus.SYNTAX_ERROR)
            self.assertFalse(artifact.gates.ast_syntax_passed)
        finally:
            os.remove(patch_path)

    def test_hard_timeout_kills_runaway_loop(self):
        infinite_loop_patch = """--- a/limiter.py
+++ b/limiter.py
@@ -1,3 +1,5 @@
+while True:
+    pass
 from collections import deque
"""
        with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False) as tf:
            tf.write(infinite_loop_patch)
            patch_path = tf.name

        try:
            with tempfile.TemporaryDirectory() as tmp_task:
                shutil.copytree("tasks/task_001_rate_limiter", tmp_task, dirs_exist_ok=True)
                with open(os.path.join(tmp_task, "task.json"), "r") as f:
                    meta = json.load(f)
                meta["limits"]["timeout_sec"] = 1
                with open(os.path.join(tmp_task, "task.json"), "w") as f:
                    json.dump(meta, f)

                artifact = evaluate_task(tmp_task, patch_path=patch_path, mode="local")
                self.assertEqual(artifact.status, EvalStatus.TIMEOUT)
                self.assertEqual(artifact.exit_code, 137)
        finally:
            os.remove(patch_path)


if __name__ == "__main__":
    unittest.main()
