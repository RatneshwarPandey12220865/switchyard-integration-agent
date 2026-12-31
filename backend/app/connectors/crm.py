from pydantic import BaseModel

from app.connectors.http import call


class Account(BaseModel):
    id: str
    name: str
    website: str
    tax_id: str | None
    tier: str
    contact_email: str
    manager_name: str
    manager_email: str
    erp_reference: str | None


def _account(raw: dict) -> Account:
    owner = raw["owner"]
    return Account(**raw, manager_name=owner["name"], manager_email=owner["email"])


async def find_accounts(query: str = "") -> list[Account]:
    accounts, cursor = [], "0"
    while cursor is not None:
        page = await call("crm", "GET", "/v1/accounts", params={"query": query, "cursor": cursor})
        accounts += [_account(raw) for raw in page["data"]]
        cursor = page["next_cursor"]
    return accounts


async def add_note(account_id: str, text: str, key: str) -> dict:
    path = f"/v1/accounts/{account_id}/notes"
    return await call("crm", "POST", path, json={"text": text}, idempotency_key=key)
