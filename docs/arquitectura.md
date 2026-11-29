# Arquitectura técnica

La CLI valida las opciones y delega en `Store` y `Orchestrator`. `Store` concentra las transacciones SQLite. `Orchestrator` construye la solicitud con el departamento, los parámetros empresariales, la memoria y los resultados de los prerrequisitos. `CodexRunner` implementa el puerto de ejecución `Runner`. Un futuro dashboard en FastAPI puede reutilizar estas capas desde un proceso de trabajo separado de las peticiones HTTP.

## Cola persistente

| Estado | Significado |
| --- | --- |
| `pending` | En espera de capacidad, del siguiente intento o de prerrequisitos. |
| `running` | Reservada por un proceso de trabajo. |
| `succeeded` | El agente devolvió texto y se guardó su respuesta. |
| `failed` | Se agotaron los intentos disponibles. |
| `blocked` | Un prerrequisito directo o transitivo terminó sin éxito. |
| `cancelled` | La parada de emergencia invalidó el intento. |

La prioridad más alta tiene preferencia. Los empates se resuelven por orden de alta. Las dependencias deben referirse a tareas previamente creadas, lo que impide ciclos. Todas deben alcanzar `succeeded` antes de poder reservar la tarea dependiente. El éxito de la ejecución indica que hay una respuesta disponible para revisión.

Las reservas y los cambios de estado se hacen con transacciones `BEGIN IMMEDIATE` y sus eventos se guardan en la misma transacción. El número de intento impide que un trabajador anterior confirme un resultado tardío. La próxima invocación real recupera reservas vencidas. Cada reserva dura el tiempo límite configurado más 30 segundos de margen. Tras un fallo recuperable el siguiente intento queda disponible después de `--retry-delay` segundos. Por defecto, cada tarea dispone de 3 intentos, con 120 segundos de ejecución y 30 segundos entre intentos. Cada invocación termina cuando alcanza su límite o se queda sin tareas elegibles. Para procesar reintentos diferidos hace falta una nueva invocación manual.

## Parada y simulación

`stop` bloquea reservas nuevas en todos los trabajadores que usen esa base y cambia la generación de control. El adaptador comprueba la generación antes del lanzamiento y durante la ejecución, con un intervalo de sondeo de hasta 250 ms más el acceso a SQLite. Ante una interrupción termina el proceso directo de Codex. Un resultado recibido tras una parada se descarta incluso si ya se hizo `resume`. Si el trabajador ha desaparecido, el estado se concilia al recuperar su reserva vencida. La parada local no garantiza cancelar trabajo ya recibido por el proveedor remoto.

`--dry-run` abre SQLite en solo lectura y muestra una instantánea de las tareas elegibles. No recupera reservas vencidas ni presupone la ejecución de prerrequisitos. Una simulación bajo parada devuelve una lista vacía.

## Datos y ejecución externa

La memoria es un almacén de pares clave y valor modificable por la CLI. Se incorporan hasta 100 entradas en orden de clave, junto con las respuestas de los prerrequisitos directos. Las respuestas de agentes se guardan en su tarea. Los eventos registran altas, intentos, resultados, bloqueos, cambios de memoria y cambios de parada. Los tiempos se guardan como segundos Unix. La base y sus archivos auxiliares quedan bajo `.businessos/`, excluido de Git.

El adaptador lanza Codex sin shell intermediario y envía la solicitud por entrada estándar. Usa un directorio local de Codex, configuración personal deshabilitada, sesión efímera y sandbox de solo lectura, con aprobación en modo `never`. Solicita desactivar la búsqueda web, la shell y los subagentes mediante configuración de Codex. El proceso recibe una lista acotada de variables del entorno. El adaptador limita la duración y vigila el tamaño de la salida. La salida de error del proveedor se descarta y se registra su código de salida. Una ejecución real puede enviar al proveedor la solicitud, la memoria y los resultados incluidos en ella. Introduce únicamente datos autorizados para ese uso.

## Verificación de la entrega

Las pruebas simulan tanto el puerto de agentes como el subproceso de Codex. Se verificó con Python 3.13 en Windows la persistencia, las prioridades, las dependencias, las reservas simultáneas, la recuperación, los reintentos, la parada, la simulación y la CLI. Pytest y Ruff no estaban instalados y el entorno no pudo obtenerlos. La ejecución autenticada, la aplicación efectiva de las opciones de sandbox por una sesión real y la compatibilidad con otras versiones de Codex quedan sin verificar. El dashboard y la ejecución programada quedan para fases posteriores.
