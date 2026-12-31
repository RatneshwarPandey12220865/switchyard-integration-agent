from app import matching
from app.connectors.crm import Account
from app.connectors.erp import Customer
from app.db import session
from app.models import Match


async def test_evidence_decides_the_status(sandbox):
    rows = {row.customer_no: row for row in await matching.refresh()}
    found = {number: (row.account_name, row.status, row.method) for number, row in rows.items()}
    assert found["CUST-00412"] == ("Bluepeak Outdoors", "certain", "ERP number in CRM")
    assert found["CUST-00418"] == ("Marigold Stores", "certain", "Same tax ID")
    assert found["CUST-00437"] == ("Cedar & Finch", "certain", "Same web domain")
    assert found["CUST-00466"] == ("Ironbark Cycles", "suggested", "Similar name")
    assert found["CUST-00502"] == (None, "unmatched", "No match found")


async def test_a_persons_decision_is_kept(sandbox):
    await matching.refresh()
    async with session() as db:
        row = await db.get(Match, "CUST-00466")
        row.status, row.decided_by = "confirmed", "asha@northline.example"
        await db.commit()
    rows = {row.customer_no: row for row in await matching.refresh()}
    assert rows["CUST-00466"].status == "confirmed"


def test_ambiguous_evidence_is_not_certain():
    def account(number):
        return Account(
            id=str(number), name=f"Branch {number}", website="same.example", tax_id="T1",
            tier="gold", contact_email="x@same.example", manager_name="M",
            manager_email="m@example.com", erp_reference=None,
        )  # fmt: skip

    customer = Customer(number="C", name="Zzz", tax_id="T1", billing_email="a@same.example")
    assert matching.guess(customer, [account(1), account(2)]).status != "certain"
