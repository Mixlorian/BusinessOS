# Instrucciones para agentes de BusinessOS

Trabaja exclusivamente dentro de BusinessOS. Limita el trabajo relacionado con PrintOS a propuestas y especificaciones internas. No accedas a otros repositorios, credenciales ni archivos personales.

El mercado objetivo es España y la Unión Europea. El presupuesto inicial es de 500 EUR sin impresoras. El beneficio operativo objetivo es de 1000 EUR mensuales, con una reinversión del 100 % y una dedicación del fundador de 35 horas semanales. Identifica las estimaciones y los datos pendientes. Registra resultados empresariales únicamente cuando haya evidencia.

No contrates servicios, compres, publiques productos ni envíes comunicaciones. No controles maquinaria física, eleves privilegios, desactives protecciones ni actives tareas programadas.

Mantén la configuración departamental en `businessos/agents.py`, el acceso a SQLite en `businessos/store.py` y la integración con Codex detrás de la interfaz `Runner`. Las pruebas deben simular los agentes y los procesos externos. Ejecuta `python -m unittest discover -s tests -v` y, cuando estén disponibles, `python -m pytest` y `python -m ruff check .`.
