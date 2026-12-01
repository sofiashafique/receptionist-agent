"""Lead capture. InMemoryCRM for dev/tests; HubSpot backend comes next."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Protocol

from app.tools.base import Tool, ToolError

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^\+?[\d\s\-()]{7,20}$")


def validate_contact(contact: str) -> str:
    c = (contact or "").strip()
    if _EMAIL.match(c) or (_PHONE.match(c) and sum(ch.isdigit() for ch in c) >= 7):
        return c
    raise ToolError(f"'{contact}' is not a valid email or phone number.")


class CRMService(Protocol):
    def upsert_lead(self, name: str, contact: str, interest: str, notes: str) -> dict: ...


@dataclass
class Lead:
    id: str
    name: str
    contact: str
    interest: str
    notes: list[str] = field(default_factory=list)


@dataclass
class InMemoryCRM:
    leads: dict[str, Lead] = field(default_factory=dict)  # keyed by normalised contact

    def upsert_lead(self, name: str, contact: str, interest: str, notes: str = "") -> dict:
        contact = validate_contact(contact)
        key = contact.lower().replace(" ", "")
        if key in self.leads:
            lead = self.leads[key]
            lead.interest = interest or lead.interest
            if notes:
                lead.notes.append(notes)
            return {"lead_id": lead.id, "status": "updated"}
        lead = Lead(uuid.uuid4().hex[:8], name.strip(), contact, interest, [notes] if notes else [])
        self.leads[key] = lead
        return {"lead_id": lead.id, "status": "created"}


def crm_tools(crm: CRMService) -> list[Tool]:
    def create_lead(name: str, contact: str, interest: str, notes: str = "") -> dict:
        return crm.upsert_lead(name, contact, interest, notes)

    return [
        Tool(
            name="create_lead",
            description=(
                "Save a potential patient who is interested in a service, so staff can follow "
                "up. Requires their name and a phone number or email."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "contact": {"type": "string", "description": "Phone number or email"},
                    "interest": {"type": "string", "description": "Service they are interested in"},
                    "notes": {"type": "string"},
                },
                "required": ["name", "contact", "interest"],
            },
            handler=create_lead,
        )
    ]
