import os
import shutil
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryFile
from typing import Protocol

OUTPUT_LIMIT = 64 * 1024
POLL_SECONDS = 0.25
ENV_KEYS = {
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC",
    "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR",
}


class AgentError(RuntimeError):
    pass


class Runner(Protocol):
    def run(self, prompt, timeout, interrupted) -> str: ...


class CodexRunner:
    def __init__(self, workspace: Path, runtime: Path):
        self.workspace = workspace
        self.runtime = runtime

    def run(self, prompt, timeout, interrupted):
        if interrupted():
            raise AgentError("Ejecución interrumpida")
        executable = shutil.which("codex")
        if executable is None:
            raise AgentError("Codex CLI no está disponible en PATH")
        # Windows puede resolver un shim .cmd, cuya ejecución implica un shell.
        if os.name == "nt" and Path(executable).suffix.lower() != ".exe":
            raise AgentError("En Windows se requiere el ejecutable nativo codex.exe")
        codex_home = self.runtime / "codex"
        for directory in (codex_home, self.runtime / "tmp"):
            if not directory.resolve().is_relative_to(self.workspace):
                raise AgentError("Directorio de ejecución fuera de BusinessOS")
            directory.mkdir(exist_ok=True)
        env = {key: value for key, value in os.environ.items() if key in ENV_KEYS}
        env.update(CODEX_HOME=str(codex_home), HOME=str(codex_home), USERPROFILE=str(codex_home))
        env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(self.runtime / "tmp")))
        args = [
            executable, "exec", "--cd", str(self.workspace), "--sandbox", "read-only",
            "--ignore-user-config", "--ephemeral", "--color", "never",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", "features.shell_tool=false", "-c", "features.unified_exec=false",
            "-c", "features.js_repl=false", "-c", "features.multi_agent=false", "-",
        ]
        deadline = time.monotonic() + timeout
        with (
            TemporaryFile(dir=self.runtime) as stdin,
            TemporaryFile(dir=self.runtime) as stdout,
            TemporaryFile(dir=self.runtime) as stderr,
        ):
            stdin.write(prompt.encode("utf-8"))
            stdin.seek(0)
            if interrupted():
                raise AgentError("Ejecución interrumpida")
            with subprocess.Popen(
                args, cwd=self.workspace, env=env, stdin=stdin, stdout=stdout, stderr=stderr,
            ) as process:
                try:
                    while True:
                        if interrupted():
                            raise AgentError("Ejecución interrumpida")
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise AgentError(f"Tiempo límite agotado ({timeout} s)")
                        if any(os.fstat(stream.fileno()).st_size > OUTPUT_LIMIT
                               for stream in (stdout, stderr)):
                            raise AgentError("Salida de Codex superior al límite")
                        try:
                            code = process.wait(timeout=min(POLL_SECONDS, remaining))
                            break
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                if os.fstat(stderr.fileno()).st_size > OUTPUT_LIMIT:
                    raise AgentError("Salida de Codex superior al límite")
                if code:
                    # stderr puede contener el prompt o detalles internos del proveedor.
                    raise AgentError(f"Codex terminó con código {code}")
                stdout.seek(0)
                answer = stdout.read(OUTPUT_LIMIT + 1)
                if len(answer) > OUTPUT_LIMIT:
                    raise AgentError("Salida de Codex superior al límite")
                if not answer.strip():
                    raise AgentError("Codex no devolvió una respuesta")
                return answer.decode("utf-8", errors="replace").strip()
