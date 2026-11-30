"""Deterministic pilot: no model-generated commands or external actions."""

TASKS = (
    ("00", "Define prioridades internas y datos pendientes para iniciar el negocio.", 100),
    ("07", "Prepara protocolo de medición de costes y calidad de las impresoras propias.", 90),
    ("03", "Diseña escenarios de rentabilidad sin inventar costes ni ventas reales.", 80),
    ("02", "Propón conceptos originales y pruebas técnicas de bajo coste.", 70),
    ("01", "Diseña un protocolo de investigación Etsy. No afirmes haber consultado la web.", 60),
    ("09", "Enumera obligaciones pendientes de verificar en fuentes oficiales.", 50),
    ("06", "Define requisitos de integración futura con PrintOS sin acceder al repositorio.", 40),
)


def seed(store):
    return store.seed_pilot(TASKS)
