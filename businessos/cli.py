import argparse
import json
import sqlite3
import sys
from pathlib import Path

from businessos.agents import AGENTS
from businessos.orchestrator import Orchestrator
from businessos.runner import CodexRunner
from businessos.store import Store


def bounded(minimum, maximum):
    def parse(value):
        number = int(value)
        if not minimum <= number <= maximum:
            raise argparse.ArgumentTypeError(f"Indica un entero entre {minimum} y {maximum}")
        return number
    return parse


def parser():
    cli = argparse.ArgumentParser(prog="businessos", description="Administración local")
    commands = cli.add_subparsers(dest="command", required=True)
    for command in ("init", "agents", "list", "stop", "resume", "status"):
        commands.add_parser(command)
    add = commands.add_parser("add")
    add.add_argument("agent", choices=AGENTS)
    add.add_argument("prompt")
    add.add_argument("--priority", type=bounded(-100, 100), default=0)
    add.add_argument("--depends-on", action="append", type=int, default=[])
    add.add_argument("--max-attempts", type=bounded(1, 10), default=3)
    add.add_argument("--timeout", type=bounded(1, 3600), default=120)
    add.add_argument("--retry-delay", type=bounded(0, 86400), default=30)
    run = commands.add_parser("run")
    mode = run.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--live", action="store_true")
    run.add_argument("--limit", type=bounded(1, 100), default=1)
    show = commands.add_parser("show")
    show.add_argument("id", type=int)
    logs = commands.add_parser("events")
    logs.add_argument("--limit", type=bounded(1, 1000), default=25)
    memory = commands.add_parser("memory").add_subparsers(dest="memory_command", required=True)
    put = memory.add_parser("set")
    put.add_argument("key")
    put.add_argument("value")
    memory.add_parser("list")
    return cli


def nonempty(value, max_length):
    if not value.strip() or len(value) > max_length:
        raise ValueError(f"El texto debe tener entre 1 y {max_length} caracteres")
    return value


def dispatch(args, store, workspace):
    match args.command:
        case "init":
            store.init()
            return {"base": str(store.path.relative_to(workspace))}
        case "add":
            return {"id": store.add(
                args.agent, nonempty(args.prompt, 16000), args.priority, args.depends_on,
                args.max_attempts, args.timeout, args.retry_delay,
            )}
        case "list":
            return store.read(
                "SELECT id, agent, priority, state, attempts, max_attempts FROM tasks ORDER BY id"
            )
        case "show":
            rows = store.read("SELECT * FROM tasks WHERE id = ?", (args.id,))
            if not rows:
                raise ValueError(f"Tarea inexistente: {args.id}")
            rows[0]["depends_on"] = [
                row["prerequisite"] for row in store.read(
                    "SELECT prerequisite FROM dependencies WHERE task_id = ? ORDER BY prerequisite",
                    (args.id,),
                )
            ]
            return rows[0]
        case "run":
            if args.dry_run:
                return {"simulación": True, "candidatas": store.preview(args.limit)}
            runner = CodexRunner(workspace, store.path.parent)
            return {"ejecuciones": Orchestrator(store, runner).run(args.limit)}
        case "stop" | "resume":
            store.set_stop(args.command == "stop")
            return store.read("SELECT stopped, generation FROM control")[0]
        case "status":
            return store.read("SELECT stopped, generation FROM control")[0]
        case "events":
            return store.read("SELECT * FROM events ORDER BY id DESC LIMIT ?", (args.limit,))
        case "memory":
            if args.memory_command == "set":
                store.put_memory(nonempty(args.key, 100), nonempty(args.value, 2000))
                return {"clave": args.key}
            return store.read("SELECT * FROM memory ORDER BY key")


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.command == "agents":
            result = [dict(id=key, name=agent.name, remit=agent.remit)
                      for key, agent in AGENTS.items()]
        else:
            workspace = Path.cwd().resolve()
            if not (workspace / ".git").exists() or not (
                workspace / "businessos" / "schema.sql"
            ).is_file():
                raise ValueError("Ejecuta el comando desde la raíz del repositorio BusinessOS")
            path = workspace / ".businessos" / "queue.sqlite3"
            auxiliary = tuple(path.with_name(path.name + s) for s in ("-journal", "-shm", "-wal"))
            for candidate in (path.parent, path, *auxiliary):
                if not candidate.resolve().is_relative_to(workspace):
                    raise ValueError("La ruta de SQLite debe permanecer dentro de BusinessOS")
            if args.command != "init" and not path.is_file():
                raise ValueError("Inicializa la base con businessos init")
            result = dispatch(args, Store(path), workspace)
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
