"""Finds which CRM account an ERP customer is.

The two systems share no ID. Evidence is tried from strongest to weakest, and only strong evidence
counts as certain. A name that merely looks alike becomes a suggestion for a person to confirm,
because a wrong match would tell one customer about another customer's order.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from sqlalchemy import select

from app.connectors import crm, erp
from app.db import session
from app.models import Match

_LEGAL = {"pvt", "ltd", "llp", "llc", "inc", "limited", "private", "co", "company", "the"}
SUGGEST_FROM = 0.6


@dataclass(frozen=True)
class Guess:
    account: crm.Account | None
    method: str
    confidence: float
    status: str


def _words(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("&", " and "))
    return " ".join(word for word in cleaned.split() if word not in _LEGAL)


def similarity(left: str, right: str) -> float:
    a, b = _words(left), _words(right)
    # Compare without spaces too, so that "Iron Bark" is close to "Ironbark".
    return max(
        SequenceMatcher(None, a, b).ratio(),
        SequenceMatcher(None, a.replace(" ", ""), b.replace(" ", "")).ratio(),
    )


def guess(customer: erp.Customer, accounts: list[crm.Account]) -> Guess:
    def only(found: list[crm.Account], method: str, confidence: float) -> Guess | None:
        # Evidence that points at two accounts proves nothing.
        return Guess(found[0], method, confidence, "certain") if len(found) == 1 else None

    domain = customer.billing_email.rpartition("@")[2].lower()
    certain = (
        only([a for a in accounts if a.erp_reference == customer.number], "ERP number in CRM", 1.0)
        or only(
            [a for a in accounts if a.tax_id and a.tax_id == customer.tax_id], "Same tax ID", 0.99
        )
        or only([a for a in accounts if a.website.lower() == domain], "Same web domain", 0.95)
    )
    if certain:
        return certain
    best = max(accounts, key=lambda a: similarity(customer.name, a.name), default=None)
    score = round(similarity(customer.name, best.name), 2) if best else 0.0
    if score >= SUGGEST_FROM:
        return Guess(best, "Similar name", score, "suggested")
    return Guess(None, "No match found", 0.0, "unmatched")


async def refresh() -> list[Match]:
    """Work out every match again. Decisions made by people are kept."""
    accounts, customers = await crm.find_accounts(), await erp.list_customers()
    async with session() as db:
        existing = {row.customer_no: row for row in await db.scalars(select(Match))}
        for customer in customers:
            row = existing.get(customer.number)
            if row and row.decided_by:
                continue
            result = guess(customer, accounts)
            values = {
                "customer_name": customer.name,
                "account_id": result.account.id if result.account else None,
                "account_name": result.account.name if result.account else None,
                "method": result.method,
                "confidence": result.confidence,
                "status": result.status,
            }
            if row:
                for name, value in values.items():
                    setattr(row, name, value)
            else:
                db.add(Match(customer_no=customer.number, **values))
        await db.commit()
        return list(await db.scalars(select(Match).order_by(Match.customer_no)))
