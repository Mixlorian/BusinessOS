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

## Ejecución y pruebas

`run --live --limit N` solicita una ejecución manual, con un máximo de N intentos. Requiere un Codex CLI compatible y un entorno de autenticación dedicado y autorizado que pueda comunicarse con su proveedor. Esta entrega se verificó con agentes simulados y no configura la autenticación. En Windows, el adaptador requiere el ejecutable nativo `codex.exe`.

Las pruebas se pueden ejecutar con la biblioteca estándar:

```powershell
python -m unittest discover -s tests -v
```

Cuando el entorno permita instalar dependencias de desarrollo:

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
```

La instalación también expone el comando `businessos`. El [diseño técnico](docs/arquitectura.md) recoge los estados, las garantías y los límites de esta versión.
