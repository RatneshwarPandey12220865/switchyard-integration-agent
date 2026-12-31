import asyncio
from datetime import date, datetime

from pydantic import BaseModel

from app.connectors.errors import Refused
from app.connectors.http import call


class Customer(BaseModel):
    number: str
    name: str
    tax_id: str | None
    billing_email: str


class OrderLine(BaseModel):
    sku: str
    description: str
    quantity: int


class Order(BaseModel):
    number: str
    customer_number: str
    customer_name: str
    status: str
    promised: date
    expected: date
    days_late: int
    value: float
    currency: str
    lines: list[OrderLine]


class Stock(BaseModel):
    sku: str
    description: str
    on_hand: int
    reorder_point: int
    lead_days: int


def _date(text: str) -> date:
    return datetime.strptime(text, "%d.%m.%Y").date()


def _order(raw: dict) -> Order:
    promised, expected = _date(raw["PromisedDate"]), _date(raw["ExpectedDate"])
    open_order = raw["Status"] == "OPEN"
    return Order(
        number=raw["OrderNo"],
        customer_number=raw["CustomerNo"],
        customer_name=raw["CustomerName"],
        status=raw["Status"].lower(),
        promised=promised,
        expected=expected,
        days_late=max(0, (expected - promised).days) if open_order else 0,
        value=float(raw["NetValue"].replace(",", "")),
        currency=raw["Currency"],
        lines=[
            OrderLine(sku=x["Sku"], description=x["Text"], quantity=x["Qty"]) for x in raw["Lines"]
        ],
    )


async def _all_pages(path: str, **params: str) -> list[dict]:
    first = await call("erp", "GET", path, params={**params, "Page": 1})
    rest = await asyncio.gather(
        *(
            call("erp", "GET", path, params={**params, "Page": page})
            for page in range(2, first["TotalPages"] + 1)
        )
    )
    return [item for page in (first, *rest) for item in page["Items"]]


async def list_customers() -> list[Customer]:
    return [
        Customer(
            number=raw["CustomerNo"],
            name=raw["Name"],
            tax_id=raw["VatNo"] or None,
            billing_email=raw["BillingEmail"],
        )
        for raw in await _all_pages("/api/Customers")
    ]


async def list_orders(status: str = "", customer_number: str = "") -> list[Order]:
    raws = await _all_pages(
        "/api/SalesOrders", Status=status.upper(), CustomerNo=customer_number.upper()
    )
    return [_order(raw) for raw in raws]


async def get_stock(sku: str) -> Stock:
    if not sku.replace("-", "").isalnum():
        raise Refused(f"'{sku}' is not a valid item code")
    raw = await call("erp", "GET", f"/api/Stock/{sku}")
    return Stock(
        sku=raw["Sku"],
        description=raw["Text"],
        on_hand=raw["OnHand"],
        reorder_point=raw["ReorderPoint"],
        lead_days=int(raw["LeadDays"]),
    )
