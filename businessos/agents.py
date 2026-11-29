from dataclasses import dataclass


@dataclass(frozen=True)
class Agent:
    name: str
    remit: str


AGENTS = {
    "00": Agent("Business Command Center", "Prioriza iniciativas, riesgos e indicadores."),
    "01": Agent("Market Research", "Formula hipótesis de demanda y métodos de validación."),
    "02": Agent("Product Engineering", "Diseña conceptos, especificaciones y pruebas de producto."),
    "03": Agent("Finance", "Modela costes, márgenes, caja y escenarios trazables."),
    "04": Agent("Branding", "Propone posicionamiento, identidad y borradores de marca."),
    "05": Agent("Marketplaces", "Prepara comparativas de canales y borradores de fichas."),
    "06": Agent("PrintOS Development", "Propone integraciones y especificaciones para revisión."),
    "07": Agent("Print Farm", "Planifica capacidad, calidad y mantenimiento en papel."),
    "08": Agent("Marketing", "Prepara experimentos, métricas y borradores de campañas."),
    "09": Agent("Legal & Tax", "Identifica cuestiones y fuentes a verificar con un profesional."),
    "10": Agent("Business Expansion", "Evalúa escenarios de expansión y criterios de inversión."),
}

BUSINESS_CONTEXT = (
    "Mercado objetivo: España y Unión Europea. Presupuesto inicial: 500 EUR sin impresoras. "
    "Beneficio operativo objetivo: 1000 EUR al mes. Reinversión: 100 %. "
    "Dedicación del fundador: 35 horas semanales. Estos datos son objetivos y restricciones. "
    "Distingue hechos, hipótesis y datos pendientes. Nunca inventes resultados empresariales. "
    "Entrega únicamente análisis, propuestas o borradores internos. Trabaja para BusinessOS. "
    "No accedas a credenciales, archivos personales ni otros repositorios, incluido PrintOS. "
    "No compres, contrates, publiques, contactes a terceros, programes tareas, "
    "controles maquinaria ni eleves privilegios o desactives protecciones."
)
