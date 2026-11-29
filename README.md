# BusinessOS

BusinessOS coordina el trabajo interno de un negocio de fabricación 3D en España y la Unión Europea. Sus parámetros iniciales son 500 EUR de presupuesto sin impresoras, un objetivo de beneficio operativo de 1000 EUR al mes, reinversión del 100 % y 35 horas semanales de dedicación del fundador. El repositorio parte con la cola y la memoria vacías.

## Inicio rápido

Desde la raíz del repositorio Git, con Python 3.13:

```powershell
python -m businessos init
python -m businessos agents
python -m businessos add 01 "Proponer un método para validar demanda" --priority 20
python -m businessos run --dry-run --limit 5
python -m businessos list
python -m businessos events
```

`init` crea `.businessos/queue.sqlite3`. Los comandos devuelven JSON. Para dar contexto a otros departamentos, usa `memory set mercado "España y Unión Europea"` y `memory list`. Usa `show ID` para consultar el resultado, el error y las dependencias de una tarea. Repite `--depends-on ID` al añadir una tarea que requiera varias entregas previas. `--help` está disponible en cada comando.

`stop` persiste la parada de emergencia y solicita la interrupción de las ejecuciones activas. Consulta el interruptor con `status`. `resume` permite que una invocación posterior tome tareas pendientes. La simulación muestra la cola elegible en ese momento y no contabiliza intentos.

## Autenticación dedicada y diagnóstico

Desde la raíz de BusinessOS, en una sesión normal de Windows y con el ejecutable nativo de Codex 0.172.0 en `PATH`:

```powershell
.\.venv\Scripts\python.exe -m businessos init
.\.venv\Scripts\python.exe -m businessos doctor
```

`doctor` devuelve JSON y código 1 si falla alguna comprobación. Informa de las versiones, la configuración de herramientas, la presencia de la autenticación dedicada, la prueba local de escritura y el estado de la cola. Puede preparar directorios locales y crear archivos de prueba temporales. La cola se abre en solo lectura.

Cuando el sandbox supere `doctor` y tengas autorización para iniciar sesión, ejecuta manualmente:

```powershell
.\.venv\Scripts\python.exe -m businessos auth-login
.\.venv\Scripts\python.exe -m businessos doctor
.\.venv\Scripts\python.exe -m businessos run --dry-run --limit 1
```

Completa el inicio de sesión de Codex en el navegador con la cuenta autorizada para BusinessOS. Codex crea su propio almacenamiento de autenticación en `.businessos/codex-auth`. Mantén ese directorio excluido de Git, con acceso limitado a la cuenta de Windows que ejecuta BusinessOS y sin `config.toml`. Inicia sesión de nuevo con el mismo comando cuando la cuenta caduque o cambie. Evita copiar archivos de autenticación o pegar claves en la terminal. El diagnóstico comprueba la presencia del archivo por sus metadatos. La validez y la identidad de la cuenta dependen del inicio de sesión.

`run --live --limit N` queda disponible para una ejecución manual posterior, con un máximo de N intentos y solo si supera la comprobación previa. Puede enviar al proveedor el texto de la tarea junto con la memoria y las respuestas de los prerrequisitos. En el entorno de la auditoría, Windows devolvió `CreateRestrictedToken (87)` y la ejecución real quedó bloqueada. Si se reproduce, revisa la compatibilidad del host con el sandbox `unelevated` o usa una sesión estándar de Windows compatible. Conserva el modo `read-only` y las protecciones del equipo.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check .
```

La instalación también expone el comando `businessos`. El [diseño técnico](docs/arquitectura.md) recoge los estados, las garantías y los límites de esta versión.
