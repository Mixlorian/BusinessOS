import os
import shutil
import sys
import time
import tomllib
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch
from uuid import uuid4

from businessos.cli import dispatch, doctor, parser
from businessos.runner import AUDITED_VERSION, DISABLED_FEATURES, AgentError, CodexRunner
from businessos.store import Store
from businessos.windows_job import windows_job_process


class SecurityTests(unittest.TestCase):
    def setUp(self):
        runtime = Path.cwd() / ".businessos"
        runtime.mkdir(exist_ok=True)
        self.runtime = runtime / f"test-{uuid4().hex}"
        self.runtime.mkdir()
        self.addCleanup(shutil.rmtree, self.runtime)
        self.runner = CodexRunner(Path.cwd(), self.runtime)
        self.runner.prepare_directories()

    def test_codex_config_passes_windows_project_paths_in_toml_value(self):
        workspace = PureWindowsPath(r"C:\Development\BusinessOS España")
        runner = CodexRunner(workspace, workspace / ".businessos")

        # Codex separa el override por el primer signo igual y la clave por puntos.
        overrides = [setting.split("=", 1) for setting in runner.configuration()]
        projects = [(key, value) for key, value in overrides if key.split(".")[0] == "projects"]
        self.assertEqual([key for key, _ in projects], ["projects"])
        self.assertEqual(tomllib.loads(f"value={projects[0][1]}")["value"], {
            str(workspace): {"trust_level": "untrusted"},
            str(runner.work): {"trust_level": "untrusted"},
        })

    def test_runner_configuration_and_environment(self):
        with (
            patch.object(self.runner, "preflight", return_value="codex.exe"),
            patch.dict(os.environ, {"OPENAI_API_KEY": "ficticia", "CODEX_HOME": "ajeno"}),
            patch("businessos.runner.windows_job_process") as launch,
        ):
            process = launch.return_value.__enter__.return_value

            def complete(*, timeout):
                args, kwargs = launch.call_args
                self.assertIn('--ignore-user-config', args[0])
                self.assertIn('--strict-config', args[0])
                self.assertIn('windows.sandbox="unelevated"', args[0])
                self.assertIn('sandbox_mode="read-only"', args[0])
                self.assertIn('approval_policy="never"', args[0])
                self.assertIn('web_search="disabled"', args[0])
                self.assertIn("mcp_servers={}", args[0])
                for feature in DISABLED_FEATURES:
                    self.assertIn(f"features.{feature}=false", args[0])
                self.assertEqual(kwargs["cwd"], self.runner.work)
                self.assertEqual(kwargs["env"]["CODEX_HOME"], str(self.runner.home))
                self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
                self.assertEqual(kwargs["stdin"].read(), b"Solicitud simulada")
                kwargs["stdout"].write(b"Respuesta")
                kwargs["stdout"].flush()
                return 0

            process.wait.side_effect = complete
            self.assertEqual(self.runner.run("Solicitud simulada", 5, lambda: False), "Respuesta")
            launch.return_value.__exit__.assert_called_once()

    def test_login_uses_only_dedicated_home(self):
        with (
            patch.object(self.runner, "check_cli", return_value="codex.exe"),
            patch.dict(os.environ, {"CODEX_ACCESS_TOKEN": "ficticio"}),
            patch("businessos.runner.subprocess.run") as run,
            patch.object(self.runner, "credential_status", return_value=True),
        ):
            run.return_value.returncode = 0
            self.runner.login()
            args, kwargs = run.call_args
            self.assertEqual(args[0], [
                "codex.exe", "login", "-c", 'cli_auth_credentials_store="file"',
            ])
            self.assertEqual(kwargs["env"]["CODEX_HOME"], str(self.runner.home))
            self.assertNotIn("CODEX_ACCESS_TOKEN", kwargs["env"])

    @unittest.skipUnless(os.name == "nt", "Requiere Codex para Windows")
    def test_cli_rejects_different_version(self):
        with (
            patch("businessos.runner.shutil.which", return_value=r"C:\Codex\codex.exe"),
            patch.object(self.runner, "local_probe") as probe,
        ):
            probe.return_value.__enter__.return_value = (lambda *_: "codex-cli 0.0.0", None)
            with self.assertRaisesRegex(AgentError, "Versión de Codex sin auditar"):
                self.runner.check_cli()

    def test_doctor_reports_queue_without_changing_it_and_missing_auth(self):
        store = Store(self.runtime / "queue.sqlite3")
        store.init()
        store.add("01", "Simulación", 0, [], 1, 10, 0)
        snapshot = store.path.read_bytes()
        with (
            patch.object(CodexRunner, "check_cli", return_value="codex.exe"),
            patch.object(CodexRunner, "check_sandbox"),
        ):
            result = doctor(store, Path.cwd())
        self.assertFalse(result["ok"])
        checks = result["comprobaciones"]
        self.assertEqual(checks["codex"]["detalle"], AUDITED_VERSION)
        self.assertFalse(checks["autenticación"]["ok"])
        self.assertEqual(checks["cola"]["detalle"]["estados"], {"pending": 1})
        self.assertEqual(store.path.read_bytes(), snapshot)

    def test_sandbox_failure_prevents_queue_reservation(self):
        store = Store(self.runtime / "queue.sqlite3")
        store.init()
        store.add("01", "Simulación", 0, [], 1, 10, 0)
        with (
            patch.object(CodexRunner, "credential_status", return_value=True),
            patch.object(CodexRunner, "check_cli", return_value="codex.exe"),
            patch.object(CodexRunner, "check_sandbox", side_effect=AgentError("sandbox")),
            self.assertRaisesRegex(AgentError, "sandbox"),
        ):
            dispatch(parser().parse_args(["run", "--live"]), store, Path.cwd())
        self.assertEqual(store.read("SELECT state, attempts FROM tasks"), [
            {"state": "pending", "attempts": 0},
        ])

    def test_sandbox_probe_requires_denial_in_its_working_directory(self):
        for write in (False, True):
            with self.subTest(write=write), patch.object(self.runner, "local_probe") as probe:
                def local(*args, cwd):
                    target = Path(args[-1])
                    self.assertEqual(cwd, target.parent)
                    self.assertEqual(target.read_bytes(), b"original")
                    if write:
                        target.write_bytes(b"modificado")
                    return "businessos-write-denied\n"

                probe.return_value.__enter__.return_value = (local, self.runner.temp)
                if write:
                    with self.assertRaisesRegex(AgentError, "bloqueo de escritura"):
                        self.runner.check_sandbox("codex.exe")
                else:
                    self.runner.check_sandbox("codex.exe")

    @unittest.skipUnless(os.name == "nt", "Requiere Job Objects de Windows")
    def test_stop_and_timeout_kill_simulated_codex_and_its_descendants(self):
        import _winapi

        for stop in (True, False):
            with self.subTest(stop=stop):
                store = Store(self.runtime / f"tree-{stop}.sqlite3")
                store.init()
                store.add("01", "Simulación", 0, [], 1, 2, 0)
                task = store.claim()
                marker = self.runtime / "pids"
                marker.unlink(missing_ok=True)
                handles = []
                leaf_code = "import time; time.sleep(120)"
                child_code = (
                    "import subprocess, sys, time; from pathlib import Path; "
                    "child = subprocess.Popen([sys.executable, '-c', sys.argv[2]]); "
                    "Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(120)"
                )
                parent_code = (
                    "import subprocess, sys, time; from pathlib import Path; "
                    "child = subprocess.Popen([sys.executable, '-c', sys.argv[2], "
                    "sys.argv[1] + '-leaf', sys.argv[3]]); "
                    "Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(120)"
                )
                leaf = marker.with_name(marker.name + "-leaf")
                leaf.unlink(missing_ok=True)

                def launch(_args, **kwargs):
                    return windows_job_process(
                        [sys.executable, "-c", parent_code, str(marker), child_code, leaf_code],
                        **kwargs,
                    )

                def interrupted():
                    if not handles and marker.is_file() and leaf.is_file():
                        pids = [path.read_text() for path in (marker, leaf)]
                        if all(pid.isdigit() for pid in pids):
                            for pid in pids:
                                handles.append(_winapi.OpenProcess(0x00100000, False, int(pid)))
                            if stop:
                                store.set_stop(True)
                    return store.interrupted(task)

                try:
                    start = time.monotonic()
                    with (
                        patch.object(self.runner, "preflight", return_value="codex.exe"),
                        patch("businessos.runner.windows_job_process", side_effect=launch),
                        self.assertRaisesRegex(AgentError, "interrumpida" if stop else "agotado"),
                    ):
                        self.runner.run("Simulación", 2, interrupted)
                    self.assertEqual(len(handles), 2)
                    for handle in handles:
                        self.assertEqual(_winapi.WaitForSingleObject(handle, 5000), 0)
                    self.assertLess(time.monotonic() - start, 10)
                finally:
                    for handle in handles:
                        _winapi.CloseHandle(handle)
