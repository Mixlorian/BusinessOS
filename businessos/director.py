"""Validate model proposals before they can become internal tasks."""

import json
from dataclasses import dataclass

from businessos.agents import AGENTS


@dataclass(frozen=True)
class Proposal:
    agent: str
    prompt: str
    priority: int


def parse_proposals(raw: str) -> tuple[Proposal, ...]:
    if len(raw) > 16000:
        raise ValueError("Plan demasiado largo")
    data = json.loads(raw)
    if not isinstance(data, list) or len(data) > 3:
        raise ValueError("Se permiten hasta tres propuestas")
    proposals = []
    seen = set()
    for item in data:
        if not isinstance(item, dict) or set(item) != {"agent", "prompt", "priority"}:
            raise ValueError("Formato de propuesta inválido")
        agent, prompt, priority = item["agent"], item["prompt"], item["priority"]
        if not isinstance(agent, str) or agent not in AGENTS or agent == "00":
            raise ValueError("Departamento inválido")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 2000:
            raise ValueError("Solicitud inválida")
        if type(priority) is not int or not 0 <= priority <= 100:
            raise ValueError("Prioridad inválida")
        key = (agent, prompt.strip())
        if key in seen:
            raise ValueError("Propuesta duplicada")
        seen.add(key)
        proposals.append(Proposal(agent, prompt.strip(), priority))
    return tuple(proposals)
