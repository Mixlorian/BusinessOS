import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryFile
from typing import Protocol
from uuid import uuid4

from businessos.windows_job import windows_job_process

OUTPUT_LIMIT = 64 * 1024
POLL_SECONDS = 0.25
AUDITED_VERSION = "codex-cli 0.172.0"
ENV_KEYS = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "LANG", "LC_ALL"}

DISABLED_FEATURES = (
    "apps", "plugins", "hooks", "shell_tool", "shell_snapshot",
    "multi_agent", "multi_agent_v2", "browser_use", "browser_use_external",
    "in_app_browser", "computer_use", "image_generation", "code_mode", "code_mode_host",
    "skill_mcp_dependency_install", "external_migration", "remote_models",
    "daemon_auto_start", "workspace_dependencies",
)
CONFIG = (
    'windows.sandbox="unelevated"', 'sandbox_mode="read-only"',
    'approval_policy="never"', 'web_search="disabled"',
    'cli_auth_credentials_store="file"', "mcp_servers={}", "project_root_markers=[]",
    "analytics.enabled=false",
    *(f"features.{name}=false" for name in DISABLED_FEATURES),
)
EXEC_OPTIONS = (
    "--skip-git-repo-check", "--sandbox", "read-only", "--strict-config",
    "--ignore-user-config", "--ignore-rules", "--ephemeral", "--color", "never",
)


class AgentError(RuntimeError):
    pass


class Runner(Protocol):
    def run(self, prompt, timeout, interrupted) -> str: ...


def codex_environment(home, temp):
    env = {key: value for key, value in os.environ.items() if key in ENV_KEYS}
    env.update(dict.fromkeys(("CODEX_HOME", "HOME", "USERPROFILE"), str(home)))
    env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(temp)))
    return env


def config_arguments(config):
    return [argument for setting in config for argument in ("-c", setting)]


class CodexRunner:
    def __init__(self, workspace: Path, runtime: Path):
        self.workspace = workspace
        self.runtime = runtime
        self.home = runtime / "codex-auth"
        self.work = runtime / "codex-work"
        self.temp = runtime / "tmp"
        self._executable = None

    def prepare_directories(self):
        for directory in (self.runtime, self.home, self.work, self.temp):
            expected = self.workspace / directory.relative_to(self.workspace)
            if directory.resolve() != expected:
                raise AgentError("Ruta de ejecución redirigida")
            directory.mkdir(exist_ok=True)
        if any(self.work.iterdir()):
            raise AgentError("codex-work debe estar vacío")
        config = self.home / "config.toml"
        if config.exists() or config.is_symlink():
            raise AgentError("El directorio autenticado debe estar libre de config.toml")

    def credential_status(self):
        # Solo metadatos. La lectura y renovación se dejan a Codex.
        auth = self.home / "auth.json"
        if auth.resolve() != auth or not auth.is_file():
            return False
        return auth.stat().st_size > 0

    def configuration(self):
        # Impide cargar capas de proyecto incluso si el directorio hereda un repositorio Git.
        paths = (self.workspace, self.work)
        # Codex divide las claves de -c por puntos. Las rutas deben ir en el valor TOML.
        projects = ", ".join(
            f'{json.dumps(str(path), ensure_ascii=False)} = {{trust_level = "untrusted"}}'
            for path in paths
        )
        return (*CONFIG, f"projects={{{projects}}}")

    def check_cli(self):
        if os.name != "nt":
            raise AgentError("El runner requiere Windows para contener el árbol de procesos")
        executable = shutil.which("codex.exe")
        if executable is None:
            raise AgentError("codex.exe no está disponible en PATH")
        binary = Path(executable)
        if not binary.is_absolute() or binary.resolve().is_relative_to(self.workspace):
            raise AgentError("Usa una instalación de Codex CLI de confianza en PATH")

        with self.local_probe(executable) as (local, _):
            version = local("--version").strip()
            if version != AUDITED_VERSION:
                raise AgentError(f"Versión de Codex sin auditar. Se requiere {AUDITED_VERSION}")
            config = config_arguments(self.configuration())
            help_text = local("exec", "--cd", str(self.work), *EXEC_OPTIONS, *config, "--help")
            if not all(flag in help_text for flag in (*EXEC_OPTIONS, "--cd", "--config")
                       if flag.startswith("--")):
                raise AgentError("La ayuda de Codex no reconoce todas las opciones requeridas")
            features = local("features", *config, "list")
            for name in DISABLED_FEATURES:
                if not re.search(rf"(?m)^{name}\s+(?!removed\b)[^\r\n]+\sfalse\s*$", features):
                    raise AgentError(f"Codex no confirma la desactivación de {name}")
            if local("mcp", *config, "list", "--json").strip() != "[]":
                raise AgentError("Codex no confirmó una lista vacía de servidores MCP")
        return executable

    @contextmanager
    def local_probe(self, executable):
        # Las sondas locales nunca reciben el directorio autenticado ni un prompt.
        probe = self.temp / f"probe-{uuid4().hex}"
        probe.mkdir()
        try:
            env = codex_environment(probe, probe)

            def local(*args, cwd=self.work):
                with (
                    TemporaryFile(dir=self.temp) as output,
                    TemporaryFile(dir=self.temp) as errors,
                    windows_job_process(
                        [executable, *args], cwd=cwd, env=env,
                        stdin=subprocess.DEVNULL, stdout=output, stderr=errors,
                    ) as process,
                ):
                    try:
                        code = process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        raise AgentError("Tiempo límite de la sonda local agotado") from None
                    if code:
                        errors.seek(0)
                        status = re.search(rb"CreateRestrictedToken failed: (\d+)",
                                           errors.read(OUTPUT_LIMIT))
                        if status:
                            raise AgentError(f"CreateRestrictedToken falló ({int(status[1])})")
                        raise AgentError(f"Codex rechazó la sonda local ({code})")
                    output.seek(0)
                    return output.read(OUTPUT_LIMIT).decode("utf-8", errors="replace")

            yield local, probe
        finally:
            shutil.rmtree(probe)

    def check_sandbox(self, executable):
        # Prueba sin modelo. La ruta sería modificable por el propio BusinessOS.
        code = (
            "from pathlib import Path\nimport sys\np = Path(sys.argv[1])\n"
            "assert p.read_bytes() == b'original'\n"
            "try:\n    p.write_bytes(b'modificado')\n"
            "except PermissionError:\n    print('businessos-write-denied')\n"
        )
        with self.local_probe(executable) as (local, probe):
            target = probe / "write-test"
            target.write_bytes(b"original")
            try:
                result = local(
                    "sandbox", *config_arguments(self.configuration()),
                    "--", sys.executable, "-I", "-S", "-c", code, str(target), cwd=probe,
                )
            except AgentError as exc:
                raise AgentError(f"No se pudo probar el sandbox unelevated: {exc}") from None
            if "businessos-write-denied" not in result.splitlines() or (
                target.read_bytes() != b"original"
            ):
                raise AgentError("El sandbox no confirmó el bloqueo de escritura")

    def preflight(self):
        self.prepare_directories()
        if not self.credential_status():
            raise AgentError("Falta la autenticación dedicada. Consulta el README")
        if self._executable is None:
            executable = self.check_cli()
            self.check_sandbox(executable)
            self._executable = executable
        return self._executable

    def login(self):
        self.prepare_directories()
        executable = self.check_cli()
        env = codex_environment(self.home, self.temp)
        result = subprocess.run(
            [executable, "login", "-c", 'cli_auth_credentials_store="file"'],
            cwd=self.work, env=env, check=False,
        )
        if result.returncode or not self.credential_status():
            raise AgentError("Codex no completó la autenticación dedicada")

    def run(self, prompt, timeout, interrupted):
        if interrupted():
            raise AgentError("Ejecución interrumpida")
        executable = self.preflight()
        env = codex_environment(self.home, self.temp)
        args = [
            executable, "exec", "--cd", str(self.work), *EXEC_OPTIONS,
            *config_arguments(self.configuration()), "-",
        ]
        deadline = time.monotonic() + timeout
        with TemporaryFile(dir=self.temp) as stdin, TemporaryFile(dir=self.temp) as stdout:
            with TemporaryFile(dir=self.temp) as stderr:
                stdin.write(prompt.encode("utf-8"))
                stdin.seek(0)
                if interrupted():
                    raise AgentError("Ejecución interrumpida")
                with windows_job_process(
                    args, cwd=self.work, env=env, stdin=stdin, stdout=stdout, stderr=stderr,
                ) as process:
                    code = self._wait(process, deadline, timeout, interrupted, stdout, stderr)
                if interrupted():
                    raise AgentError("Ejecución interrumpida")
                if os.fstat(stderr.fileno()).st_size > OUTPUT_LIMIT:
                    raise AgentError("Salida de Codex superior al límite")
                if code:
                    raise AgentError(f"Codex terminó con código {code}")
                stdout.seek(0)
                answer = stdout.read(OUTPUT_LIMIT + 1)
        if len(answer) > OUTPUT_LIMIT:
            raise AgentError("Salida de Codex superior al límite")
        if not answer.strip():
            raise AgentError("Codex no devolvió una respuesta")
        return answer.decode("utf-8", errors="replace").strip()

    @staticmethod
    def _wait(process, deadline, timeout, interrupted, stdout, stderr):
        while True:
            if interrupted():
                raise AgentError("Ejecución interrumpida")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AgentError(f"Tiempo límite agotado ({timeout} s)")
            if any(os.fstat(stream.fileno()).st_size > OUTPUT_LIMIT for stream in (stdout, stderr)):
                raise AgentError("Salida de Codex superior al límite")
            try:
                return process.wait(timeout=min(POLL_SECONDS, remaining))
            except subprocess.TimeoutExpired:
                continue
