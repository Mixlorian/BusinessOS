import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

LEASE_GRACE = 30

READY = """
    state = 'pending' AND available_at <= ?
    AND NOT EXISTS (
        SELECT 1 FROM dependencies d JOIN tasks p ON p.id = d.prerequisite
        WHERE d.task_id = tasks.id AND p.state != 'succeeded'
    )
    ORDER BY priority DESC, id
"""


class Store:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self, readonly=False):
        target = self.path.resolve().as_uri() + "?mode=ro" if readonly else self.path
        db = sqlite3.connect(target, uri=readonly)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def init(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))

    @contextmanager
    def _write(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def read(self, sql, parameters=()):
        with closing(self._connect(readonly=True)) as db:
            return [dict(row) for row in db.execute(sql, parameters)]

    def health(self):
        if not self.path.is_file():
            raise ValueError("Inicializa la base con businessos init")
        with closing(self._connect(readonly=True)) as db, db:
            db.execute("BEGIN")
            control = self._control(db)
            if control is None:
                raise ValueError("Falta el registro de control de la cola")
            counts = dict(db.execute("SELECT state, count(*) FROM tasks GROUP BY state"))
            expired = db.execute(
                "SELECT count(*) FROM tasks WHERE state = 'running' AND lease_until <= ?",
                (time.time(),),
            ).fetchone()[0]
            return {
                "detenida": bool(control["stopped"]), "estados": counts,
                "reservas_vencidas": expired,
            }

    @staticmethod
    def _event(db, kind, detail="", task_id=None):
        db.execute(
            "INSERT INTO events (timestamp, kind, detail, task_id) VALUES (?, ?, ?, ?)",
            (time.time(), kind, detail, task_id),
        )

    def add(self, agent, prompt, priority, depends, max_attempts, timeout, retry_delay):
        with self._write() as db:
            task_id = db.execute(
                """INSERT INTO tasks (agent, prompt, priority, max_attempts, timeout, retry_delay)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (agent, prompt, priority, max_attempts, timeout, retry_delay),
            ).lastrowid
            for prerequisite in dict.fromkeys(depends):
                if prerequisite >= task_id or not db.execute(
                    "SELECT 1 FROM tasks WHERE id = ?", (prerequisite,)
                ).fetchone():
                    raise ValueError(f"Dependencia inexistente: {prerequisite}")
                db.execute("INSERT INTO dependencies VALUES (?, ?)", (task_id, prerequisite))
            self._event(db, "queued", task_id=task_id)
            self._block(db)
            return task_id

    def _block(self, db):
        rows = db.execute(
            """WITH RECURSIVE unavailable(id) AS (
                   SELECT id FROM tasks WHERE state IN ('failed', 'blocked', 'cancelled')
                   UNION
                   SELECT d.task_id FROM dependencies d JOIN unavailable u
                   ON d.prerequisite = u.id
               )
               UPDATE tasks SET state = 'blocked', error = 'Dependencia sin éxito'
               WHERE state = 'pending' AND id IN (SELECT id FROM unavailable)
               RETURNING id"""
        ).fetchall()
        for row in rows:
            self._event(db, "blocked", "Dependencia sin éxito", row["id"])

    @staticmethod
    def _control(db):
        return db.execute("SELECT stopped, generation FROM control WHERE id = 1").fetchone()

    def set_stop(self, stopped):
        with self._write() as db:
            if self._control(db)["stopped"] != stopped:
                db.execute(
                    "UPDATE control SET stopped = ?, generation = generation + ? WHERE id = 1",
                    (stopped, int(stopped)),
                )
                self._event(db, "stopped" if stopped else "resumed")

    def interrupted(self, task):
        return bool(self.read(
            """SELECT 1 FROM control c JOIN tasks t ON t.id = ?
               WHERE c.stopped OR c.generation != ? OR t.state != 'running'
                  OR t.attempts != ? OR t.lease_until <= ?""",
            (task["id"], task["generation"], task["attempts"], time.time()),
        ))

    def preview(self, limit):
        return self.read(
            "SELECT id, agent, priority, attempts FROM tasks WHERE "
            "(SELECT stopped FROM control WHERE id = 1) = 0 AND " + READY + " LIMIT ?",
            (time.time(), limit),
        )

    def _settle(self, db, task, generation, result, error, now):
        if task["generation"] != generation:
            state, result, error = "cancelled", None, "Parada de emergencia"
        elif error is None:
            state = "succeeded"
        elif task["attempts"] < task["max_attempts"]:
            state = "pending"
        else:
            state = "failed"
        db.execute(
            """UPDATE tasks SET state = ?, result = ?, error = ?, lease_until = NULL,
                      available_at = ? WHERE id = ?""",
            (state, result, error, now + task["retry_delay"], task["id"]),
        )
        self._event(db, "retry" if state == "pending" else state, error or "", task["id"])

    def claim(self):
        with self._write() as db:
            now = time.time()
            control = self._control(db)
            expired = db.execute(
                "SELECT * FROM tasks WHERE state = 'running' AND lease_until <= ?", (now,)
            ).fetchall()
            for task in expired:
                self._settle(db, task, control["generation"], None, "Reserva vencida", now)
            self._block(db)
            if control["stopped"] or db.execute(
                "SELECT 1 FROM tasks WHERE state = 'running' LIMIT 1"
            ).fetchone():
                return None
            task = db.execute(
                "SELECT * FROM tasks WHERE " + READY + " LIMIT 1", (now,)
            ).fetchone()
            if task is None:
                return None
            claimed = db.execute(
                """UPDATE tasks SET state = 'running', attempts = attempts + 1, generation = ?,
                          lease_until = ?, error = NULL WHERE id = ? RETURNING *""",
                (control["generation"], now + task["timeout"] + LEASE_GRACE, task["id"]),
            ).fetchone()
            self._event(db, "started", f"Intento {claimed['attempts']}", task["id"])
            return dict(claimed)

    def finish(self, task, *, result=None, error=None):
        with self._write() as db:
            current = db.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone()
            if current["state"] != "running" or current["attempts"] != task["attempts"]:
                return
            now = time.time()
            if current["lease_until"] <= now:
                result, error = None, "Reserva vencida"
            self._settle(db, current, self._control(db)["generation"], result, error, now)
            self._block(db)

    def put_memory(self, key, value):
        if not isinstance(key, str) or not key.strip() or len(key) > 100:
            raise ValueError("Clave de memoria inválida")
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError("Valor de memoria inválido o demasiado largo")
        with self._write() as db:
            exists = db.execute("SELECT 1 FROM memory WHERE key = ?", (key,)).fetchone()
            if not exists and db.execute("SELECT count(*) FROM memory").fetchone()[0] >= 100:
                raise ValueError("Límite de 100 entradas de memoria alcanzado")
            db.execute(
                """INSERT INTO memory VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET
                   value = excluded.value, updated_at = excluded.updated_at""",
                (key, value, time.time()),
            )
            self._event(db, "memory_updated", key)

    def context(self, task_id):
        with closing(self._connect(readonly=True)) as db, db:
            db.execute("BEGIN")
            return {
                "memoria": dict(db.execute("SELECT key, value FROM memory ORDER BY key LIMIT 100")),
                "dependencias": dict(db.execute(
                    """SELECT p.id, p.result FROM dependencies d JOIN tasks p
                       ON p.id = d.prerequisite WHERE d.task_id = ? ORDER BY p.id""",
                    (task_id,),
                )),
            }

    def seed_pilot(self, tasks):
        with self._write() as db:
            if self._control(db)["stopped"]:
                return []
            ids = []
            for agent, prompt, priority in tasks:
                if db.execute(
                    "SELECT 1 FROM tasks WHERE agent = ? AND prompt = ?", (agent, prompt)
                ).fetchone():
                    continue
                task_id = db.execute(
                    """INSERT INTO tasks
                       (agent, prompt, priority, max_attempts, timeout, retry_delay)
                       VALUES (?, ?, ?, 2, 1800, 7200)""",
                    (agent, prompt, priority),
                ).lastrowid
                self._event(db, "queued", "Piloto autónomo", task_id)
                ids.append(task_id)
            return ids
