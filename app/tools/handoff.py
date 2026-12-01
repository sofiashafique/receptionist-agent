"""Escalate to a human. InMemoryNotifier for dev/tests; email/n8n webhook backend comes next."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.tools.base import Tool
from app.tools.crm import validate_contact


class Notifier(Protocol):
    def notify(self, subject: str, body: str) -> None: ...


@dataclass
class InMemoryNotifier:
    sent: list[tuple[str, str]] = field(default_factory=list)

    def notify(self, subject: str, body: str) -> None:
        self.sent.append((subject, body))


def handoff_tools(notifier: Notifier) -> list[Tool]:
    def handoff_to_human(name: str, contact: str, question: str) -> dict:
        contact = validate_contact(contact)
        notifier.notify(
            subject=f"Patient question needs a human: {name}",
            body=f"Name: {name}\nContact: {contact}\nQuestion: {question}",
        )
        return {"status": "sent", "message": "A staff member will contact the patient."}

    return [
        Tool(
            name="handoff_to_human",
            description=(
                "Pass the conversation to clinic staff when the documents don't answer the "
                "question, the patient asks for a person, or the request needs a human decision."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "contact": {"type": "string", "description": "Phone number or email"},
                    "question": {"type": "string", "description": "Summary of what they need"},
                },
                "required": ["name", "contact", "question"],
            },
            handler=handoff_to_human,
        )
    ]
