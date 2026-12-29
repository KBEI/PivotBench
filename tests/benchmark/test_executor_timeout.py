"""Host process lifecycle tests. The child is Python, never Docker or a shell."""

from __future__ import annotations

from contextlib import nullcontext
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from pivotbench.envs.enterprise import executor


class ExecutorTimeoutTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_child(self, script, timeout=1.0):
        # The remaining arguments are inert argv entries for this Python script.
        runner = executor.AttackerExecutor(
            timeout=timeout,
            compose_file=self.root / "unused.yml",
            project_dir=self.root,
            compose_command=[sys.executable, "-I", "-B", "-c", script],
            attacker_service="unused",
            node_services={},
        )
        return runner._exec_service("unused", [], "test", "local")

    def test_exit_status_and_both_streams(self):
        for code in (0, 7):
            with self.subTest(code=code):
                result = self.run_child(
                    "import sys; print('out'); print('err', file=sys.stderr); "
                    f"sys.exit({code})", timeout=5,
                )
                self.assertEqual(result["returncode"], code)
                self.assertEqual(result["stdout"], "out\n")
                self.assertEqual(result["stderr"], "err\n")
                self.assertNotIn("error", result)

    def test_large_output_does_not_block(self):
        result = self.run_child(
            "import sys; sys.stdout.write('a'*262144); sys.stderr.write('b'*262144)",
            timeout=5,
        )
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["stdout"], "a" * 262144)
        self.assertEqual(result["stderr"], "b" * 262144)

    def test_timeout_preserves_partial_output(self):
        result = self.run_child(
            "import sys, time; print('out', flush=True); "
            "print('err', file=sys.stderr, flush=True); time.sleep(5)"
        )
        self.assertEqual(result["error"], "attacker command timed out")
        self.assertNotIn("returncode", result)
        self.assertEqual(result["stdout"], "out\n")
        self.assertEqual(result["stderr"], "err\n")

    def test_tree_cleanup_releases_inherited_streams(self):
        self.check_inherited_streams(simulate_failure=False)

    def test_inherited_streams_do_not_block_when_tree_cleanup_fails(self):
        self.check_inherited_streams(simulate_failure=True)

    def check_inherited_streams(self, *, simulate_failure):
        # Keep inherited handles open until the caller returns. The independent
        # safety deadline also lets the test finish on a regressed implementation.
        child = """
import os
import time
from pathlib import Path
root = Path.cwd()
os.chdir(root.parent)
print('ready', flush=True)
deadline = time.monotonic() + 6
while not (root / 'release').exists() and time.monotonic() < deadline:
    time.sleep(0.02)
(root / 'finished').touch()
"""
        parent = (
            "import sys, subprocess, time; "
            f"subprocess.Popen([sys.executable, '-I', '-B', '-c', {child!r}], "
            "stdout=sys.stdout, stderr=sys.stderr); time.sleep(6)"
        )
        if not simulate_failure:
            failure = nullcontext()
        elif os.name == "nt":
            failure = patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1))
        else:
            failure = patch.object(os, "killpg", side_effect=PermissionError("denied"))
        check_logs = self.assertLogs if simulate_failure else self.assertNoLogs
        with failure, check_logs(executor.__name__, level="WARNING"):
            start = time.monotonic()
            try:
                result = self.run_child(parent)
                elapsed = time.monotonic() - start
            finally:
                (self.root / "release").touch()
                deadline = time.monotonic() + (2 if simulate_failure else 0.3)
                while not (self.root / "finished").exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
        # Only a surviving descendant can acknowledge the release signal.
        self.assertEqual((self.root / "finished").exists(), simulate_failure)
        self.assertLess(elapsed, 4)
        self.assertEqual(result["error"], "attacker command timed out")
        self.assertEqual(result["stdout"], "ready\n")

    def test_cleanup_shares_a_single_deadline(self):
        process = Mock(pid=123, returncode=None)
        process.poll.return_value = None
        process.kill.side_effect = PermissionError("denied")
        process.wait.side_effect = subprocess.TimeoutExpired("test", 0)
        if os.name == "nt":
            failure = patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("taskkill", 1))
        else:
            failure = patch.object(os, "killpg", side_effect=PermissionError("denied"))
        with failure as terminate, patch.object(executor, "time") as clock:
            clock.monotonic.side_effect = [1.0, 1.75]
            with self.assertLogs(executor.__name__, level="WARNING") as messages:
                executor._terminate_process_tree(process)
        self.assertTrue(any("cleanup deadline" in line for line in messages.output))
        process.kill.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=0.25)
        if os.name == "nt":
            self.assertLessEqual(terminate.call_args.kwargs["timeout"], 0.75)
        else:
            terminate.assert_called_once_with(process.pid, executor.signal.SIGKILL)
