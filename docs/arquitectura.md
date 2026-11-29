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

`stop` bloquea reservas nuevas en todos los trabajadores que usen esa base y cambia la generación de control. El adaptador comprueba la generación antes del lanzamiento y durante la ejecución, con un intervalo de sondeo de hasta 250 ms más el acceso a SQLite. En Windows, el proceso se crea suspendido y se incorpora a un Job Object sin permiso de separación antes de reanudarse. El cierre del Job termina el proceso y sus descendientes incluso si el proceso principal ya salió. Se cierra al terminar, por error, por tiempo límite, por parada y cuando Windows cierra los handles del trabajador. Si Windows impide la asignación al Job, se termina el proceso aún suspendido. Un resultado recibido tras una parada se descarta incluso si ya se hizo `resume`. Si el trabajador ha desaparecido, el estado se concilia al recuperar su reserva vencida. Un trabajo ya recibido por el proveedor puede continuar después de la parada local.

`--dry-run` abre SQLite en solo lectura y muestra una instantánea de las tareas elegibles. No recupera reservas vencidas ni presupone la ejecución de prerrequisitos. Una simulación bajo parada devuelve una lista vacía.

## Datos y ejecución externa

La memoria es un almacén de pares clave y valor modificable por la CLI. Se incorporan hasta 100 entradas en orden de clave, junto con las respuestas de los prerrequisitos directos. Las respuestas de agentes se guardan en su tarea. Los eventos registran altas, intentos, resultados, bloqueos, cambios de memoria y cambios de parada. Los tiempos se guardan como segundos Unix. La base y sus archivos auxiliares quedan bajo `.businessos/`, excluido de Git.

El adaptador lanza el ejecutable nativo de Codex con una lista de argumentos y envía el prompt por entrada estándar. El directorio de trabajo `.businessos/codex-work` se mantiene vacío. Se deshabilitan la configuración de usuario y las reglas, se marca el proyecto como no confiable y se solicita una sesión efímera. El proceso recibe una lista acotada de variables, con `CODEX_HOME` dedicado y almacenamiento de autenticación `file`. Los temporales quedan en `.businessos/tmp`. El adaptador limita la duración y vigila el tamaño de la salida. Registra el código de salida cuando falla Codex y descarta su stderr.

El runner fija el sandbox de Windows en `unelevated`, la política en `read-only` y las aprobaciones en `never`. Deshabilita la herramienta de shell, conectores, plugins, hooks, búsqueda web, herramientas de navegador, control del escritorio y subagentes. Solicita una lista vacía de servidores MCP. Antes de reservar una tarea real, verifica la versión, las opciones y los indicadores de herramientas, enumera la configuración MCP local y ejecuta una prueba del sandbox. Cualquier fallo de la comprobación previa impide reservar tareas. La comprobación se repite al iniciar otra invocación.

## Verificación y límites

- `doctor` usa un directorio de Codex temporal vacío para ejecutar las sondas locales. Valida Python 3.13 o posterior y SQLite 3.35 o posterior. Consulta en una sola transacción de solo lectura el interruptor de parada, el recuento de tareas por estado y las reservas vencidas, sin recuperar ni reservar tareas.
- La autenticación dedicada se confirma por presencia y tamaño del archivo. Para comprobar una sesión de proveedor hace falta un inicio de sesión autorizado. La auditoría no inició sesión, no abrió archivos de credenciales y no envió solicitudes a un modelo.
- Codex 0.172.0 aceptó los argumentos de `exec` en la sonda de ayuda, confirmó los indicadores de herramientas desactivadas y devolvió una lista MCP vacía. En Windows mantiene activado el indicador interno `unified_exec` aun solicitando su desactivación. El runner usa `shell_tool=false` como control de disponibilidad de la shell. La auditoría no observó el inventario de herramientas ni probó llamadas de un agente autenticado. Una actualización de Codex requiere repetir estas comprobaciones y revisar el cambio de versión antes de usarla.
- La sonda del sandbox ejecuta un programa local sin modelo. Exige que pueda leer un archivo de prueba y que Windows le deniegue modificarlo. En el entorno auditado falló antes de ejecutarlo con `CreateRestrictedToken (87)`. Este resultado deja sin verificar la denegación efectiva de escritura en Windows en ese host. El runner bloquea la ejecución real ante ese error. La sonda de escritura no equivale a verificar acceso a cada ruta o capacidad de una sesión de agente.
- La prueba de integración sustituye Codex por procesos Python locales. Comprueba con handles de Windows que un hijo y un nieto terminan tanto al activar `stop` en SQLite como al agotar el timeout.
- Git ignora el perfil autenticado, la base SQLite y sus archivos auxiliares, los temporales y los logs. La exclusión de Git evita incorporarlos por accidente. Protege el directorio con los permisos de la cuenta operadora.
