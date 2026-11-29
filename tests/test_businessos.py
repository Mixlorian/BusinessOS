import io
import os
import shutil
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from businessos.cli import dispatch, main, parser
from businessos.orchestrator import Orchestrator
from businessos.runner import AgentError, CodexRunner
from businessos.store import Store


class FakeRunner:
    def __init__(self, action=None):
        self.prompts = []
        self.action = action

    def run(self, prompt, timeout, interrupted):
        self.prompts.append(prompt)
        if self.action:
            self.action(interrupted)
        return "Respuesta simulada"


class QueueTests(unittest.TestCase):
    def setUp(self):
        runtime = Path.cwd() / ".businessos"
        runtime.mkdir(exist_ok=True)
        self.workspace = runtime / f"test-{uuid4().hex}"
        self.workspace.mkdir()
        self.addCleanup(shutil.rmtree, self.workspace)
        self.store = Store(self.workspace / "test.sqlite3")
        self.store.init()

    def add(self, priority=0, depends=(), attempts=2, delay=0):
        return self.store.add("01", "Analizar hipótesis", priority, depends, attempts, 10, delay)

    def task(self, task_id):
        return self.store.read("SELECT * FROM tasks WHERE id = ?", (task_id,))[0]

    def test_priority_dependencies_memory_and_persistence(self):
        first = self.add()
        dependent = self.add(priority=90, depends=[first, first])
        high = self.add(priority=20)
        self.store.put_memory("mercado", "España")
        runner = FakeRunner()
        store = Store(self.store.path)
        runs = Orchestrator(store, runner).run(10)
        self.assertEqual([run["id"] for run in runs], [high, first, dependent])
        self.assertIn("Market Research", runner.prompts[0])
        self.assertIn("España", runner.prompts[0])
        self.assertNotIn("Respuesta simulada", runner.prompts[0])
        self.assertIn("Respuesta simulada", runner.prompts[-1])
        self.assertEqual(self.task(dependent)["state"], "succeeded")

    def test_failure_retry_delay_and_transitive_block(self):
        first = self.add(delay=60)
        dependent = self.add(depends=[first])
        last = self.add(depends=[dependent])

        def fail(_):
            raise AgentError("Tiempo límite agotado")

        runner = FakeRunner(fail)
        orchestrator = Orchestrator(self.store, runner)
        self.assertEqual(len(orchestrator.run(10)), 1)
        self.assertEqual(self.task(first)["state"], "pending")
        self.assertEqual(self.store.preview(10), [])
        tomorrow = self.task(first)["available_at"] + 1
        with patch("businessos.store.time.time", return_value=tomorrow):
            orchestrator.run(1)
        self.assertEqual(self.task(first)["state"], "failed")
        self.assertEqual(self.task(last)["state"], "blocked")
        self.assertEqual(
            [event["kind"] for event in self.store.read("SELECT kind FROM events ORDER BY id")],
            ["queued", "queued", "queued", "started", "retry",
             "started", "failed", "blocked", "blocked"],
        )

    def test_stop_resume_invalidates_running_attempt(self):
        first = self.add()
        second = self.add()

        def stop(interrupted):
            self.store.set_stop(True)
            self.assertEqual(self.store.preview(10), [])
            self.assertIsNone(self.store.claim())
            self.store.set_stop(False)
            self.assertTrue(interrupted())

        Orchestrator(self.store, FakeRunner(stop)).run(1)
        self.assertEqual(self.task(first)["state"], "cancelled")
        self.assertEqual(self.task(second)["state"], "pending")
        Orchestrator(self.store, FakeRunner()).run(1)
        self.assertEqual(self.task(second)["state"], "succeeded")

    def test_expired_claim_and_late_result(self):
        task_id = self.add()
        old = self.store.claim()
        with patch("businessos.store.time.time", return_value=old["lease_until"] + 1):
            new = self.store.claim()
            self.store.finish(old, result="Respuesta tardía")
            self.store.finish(new, result="Respuesta vigente")
        self.assertEqual(self.task(task_id)["attempts"], 2)
        self.assertEqual(self.task(task_id)["result"], "Respuesta vigente")

    def test_concurrent_workers_cannot_claim_the_same_task(self):
        task_id = self.add()
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: self.store.claim(), range(2)))
        self.assertEqual([row["id"] for row in results if row], [task_id])

    def test_invalid_dependency_rolls_back(self):
        for dependency in (-1, 1, 999):
            with self.assertRaises(ValueError):
                self.add(depends=[dependency])
        self.assertEqual(self.store.read("SELECT * FROM tasks"), [])
        self.assertEqual(self.store.read("SELECT * FROM events"), [])

    def test_cli_dry_run_neither_writes_nor_starts_a_runner(self):
        task_id = self.add()
        snapshot = self.store.path.read_bytes()
        args = parser().parse_args(["run", "--dry-run"])
        with patch("businessos.cli.CodexRunner") as runner:
            result = dispatch(args, self.store, self.workspace)
        runner.assert_not_called()
        self.assertEqual(result["candidatas"][0]["id"], task_id)
        self.assertEqual(self.store.path.read_bytes(), snapshot)

    def test_cli_entry_point(self):
        (self.workspace / ".git").mkdir()
        (self.workspace / "businessos").mkdir()
        (self.workspace / "businessos" / "schema.sql").touch()
        with patch("pathlib.Path.cwd", return_value=self.workspace), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["init"]), 0)
            self.assertEqual(main(["add", "00", "Planificar"]), 0)
            self.assertEqual(main(["run", "--dry-run"]), 0)
            self.assertEqual(main(["stop"]), 0)
            self.assertEqual(main(["resume"]), 0)
        self.assertTrue((self.workspace / ".businessos" / "queue.sqlite3").is_file())

    def test_codex_adapter_uses_local_paths_and_excludes_environment_secrets(self):
        runner = CodexRunner(self.workspace, self.workspace)
        with (
            patch("businessos.runner.shutil.which", return_value="codex.exe"),
            patch.dict(os.environ, {"OPENAI_API_KEY": "clave ficticia"}),
            patch("businessos.runner.subprocess.Popen") as popen,
        ):
            process = popen.return_value.__enter__.return_value
            process.poll.return_value = 0

            def complete(*, timeout):
                args, kwargs = popen.call_args
                self.assertIn("read-only", args[0])
                self.assertIn("--ignore-user-config", args[0])
                self.assertEqual(kwargs["cwd"], self.workspace)
                self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
                self.assertEqual(kwargs["stdin"].read(), "Solicitud".encode())
                kwargs["stdout"].write(b"Respuesta")
                kwargs["stdout"].flush()
                return 0

            process.wait.side_effect = complete
            self.assertEqual(runner.run("Solicitud", 5, lambda: False), "Respuesta")
            process.kill.assert_not_called()

    def test_codex_adapter_kills_interrupted_or_timed_out_process(self):
        runner = CodexRunner(self.workspace, self.workspace)
        for stop in (True, False):
            with (
                self.subTest(stop=stop),
                patch("businessos.runner.shutil.which", return_value="codex.exe"),
                patch("businessos.runner.subprocess.Popen") as popen,
                patch("businessos.runner.time.monotonic", side_effect=[0, 0, 2]),
            ):
                process = popen.return_value.__enter__.return_value
                process.poll.return_value = None
                process.wait.side_effect = [subprocess.TimeoutExpired("codex", 0.25), -1]
                checks = iter([False, False, False, stop])
                with self.assertRaisesRegex(AgentError, "interrumpida" if stop else "agotado"):
                    runner.run("Solicitud", 1, lambda: next(checks))
                process.kill.assert_called_once()
