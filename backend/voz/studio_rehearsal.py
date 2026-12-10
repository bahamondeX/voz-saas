"""A finite rehearsal of the saved draft. Private text selects a script and never becomes a reply."""

import re
from typing import Literal

from pydantic import BaseModel

Language = Literal["es", "en", "pt"]
Scenario = Literal["reception", "appointment"]
Escalation = Literal["message", "team", "review"]
Action = Literal["calendar_availability", "prepare_appointment"]

SCHEDULE = re.compile(
    r"\b(?:agend\w*|citas?|turnos?|reserv\w*|schedul\w*|appointments?|book(?:ing|ings|ed)?|marcaç\w*)\b",
    re.IGNORECASE,
)
NO_SCHEDULE = re.compile(
    r"\b(?:sin|no|sem|never|without|do not|don't)\s+(?:\w+\s+){0,2}"
    r"(?:agend\w*|citas?|reserv\w*|schedul\w*|appointments?|book\w*)\b", re.IGNORECASE,
)
MESSAGE = re.compile(r"\b(?:mensaj\w*|mensag\w*|message\w*|tomar nota)\b", re.IGNORECASE)
TEAM = re.compile(r"\b(?:deriv\w*|escal\w*|transf\w*|encaminh\w*|refer\w*|hand\s*off)\b", re.IGNORECASE)


NEGATION = re.compile(r"\b(?:no|not|sin|never|don't|without|sem|não|nunca)\b", re.IGNORECASE)


class Turn(BaseModel):
    speaker: Literal["agent", "caller"]
    text: str


class Rehearsal(BaseModel):
    version: int
    simulated: Literal[True] = True
    chargeCents: Literal[0] = 0
    scenario: Scenario
    actions: list[Action]
    escalation: Escalation
    turns: list[Turn]


SCRIPTS = {
    "es": {
        "reception": ("Tengo una consulta para recepción.", "Cuéntame el motivo de tu consulta."),
        "appointment": ("Quisiera solicitar una cita.", "¿Qué servicio necesitas y qué horario prefieres?"),
        "availability": "El borrador permite consultar disponibilidad en Google Calendar. El ensayo no consultó horarios.",
        "prepare": "Puedo preparar una solicitud para revisión. El ensayo no creó una cita.",
        "escalate": "Necesito que una persona revise mi caso.",
        "message": "Puedo tomar un mensaje para el equipo. Este ensayo no lo envía.",
        "team": "El siguiente paso sería derivar el caso al equipo. El ensayo no hizo una transferencia.",
        "review": "Este caso requiere revisión humana. El ensayo termina aquí.",
    },
    "en": {
        "reception": ("I have a question for the front desk.", "What can the front desk help with?"),
        "appointment": ("I'd like to request an appointment.", "What service do you need and what time works for you?"),
        "availability": "The draft permits checking Google Calendar availability. This rehearsal did not check any times.",
        "prepare": "I can prepare a request for review. This rehearsal did not create an appointment.",
        "escalate": "I need someone to review my request.",
        "message": "I can take a message for the team. This rehearsal does not send it.",
        "team": "The next step would be to hand this over to the team. This rehearsal made no transfer.",
        "review": "This request needs human review. The rehearsal ends here.",
    },
    "pt": {
        "reception": ("Tenho uma dúvida para a recepção.", "Qual é o motivo da sua consulta?"),
        "appointment": ("Quero solicitar um agendamento.", "Qual serviço você precisa e qual horário prefere?"),
        "availability": "O rascunho permite consultar a disponibilidade no Google Calendar. O ensaio não consultou horários.",
        "prepare": "Posso preparar uma solicitação para revisão. O ensaio não criou um agendamento.",
        "escalate": "Preciso que alguém analise meu caso.",
        "message": "Posso anotar uma mensagem para a equipe. O ensaio não a envia.",
        "team": "O próximo passo seria encaminhar o caso à equipe. O ensaio não fez uma transferência.",
        "review": "Este caso precisa de revisão humana. O ensaio termina aqui.",
    },
}


def build_rehearsal(
    *, version: int, language: Language, greeting: str, task_text: str, fallback: str,
    can_read_calendar: bool, can_prepare_appointment: bool,
) -> Rehearsal:
    """Project the configured path to a finite script without executing any action."""
    script = SCRIPTS[language]
    scenario: Scenario = "reception"
    if not NO_SCHEDULE.search(task_text) and (can_prepare_appointment or SCHEDULE.search(task_text)):
        scenario = "appointment"
    caller, reply = script[scenario]
    actions: list[Action] = []
    if scenario == "appointment":
        if can_read_calendar:
            actions.append("calendar_availability")
            reply += " " + script["availability"]
        if can_prepare_appointment:
            actions.append("prepare_appointment")
            reply += " " + script["prepare"]

    escalation: Escalation = "review"
    # Use only recognized positive clauses. A prohibition never becomes a simulated action.
    clauses = [clause for clause in re.split(r"[.;,!\n]", fallback) if not NEGATION.search(clause)]
    if any(MESSAGE.search(clause) for clause in clauses):
        escalation = "message"
    elif any(TEAM.search(clause) for clause in clauses):
        escalation = "team"

    return Rehearsal(
        version=version, scenario=scenario, actions=actions, escalation=escalation,
        turns=[
            Turn(speaker="agent", text=greeting),
            Turn(speaker="caller", text=caller),
            Turn(speaker="agent", text=reply),
            Turn(speaker="caller", text=script["escalate"]),
            Turn(speaker="agent", text=script[escalation]),
        ],
    )
