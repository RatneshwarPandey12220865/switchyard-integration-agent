"""The company's data. The CRM and ERP describe the same customers but were filled in by
different people, so names differ, some references are missing and one customer has no match."""

from datetime import date, timedelta

OWNERS = {
    "priya": ("Priya Raman", "priya.raman@northline.example"),
    "daniel": ("Daniel Okafor", "daniel.okafor@northline.example"),
    "sofia": ("Sofia Lindqvist", "sofia.lindqvist@northline.example"),
}

# id, name, website, tax ID, owner, contact, tier, ERP customer number as typed into the CRM
_ACCOUNTS = [
    ("acc_1001", "Bluepeak Outdoors", "bluepeak.example", "29ABCDE1234F1Z5", "priya", "ritu@bluepeak.example", "gold", "CUST-00412"),
    ("acc_1002", "Marigold Stores", "marigold.example", "27PQRSX9876L1Z2", "priya", "ops@marigold.example", "silver", None),
    ("acc_1003", "Tidewater Hotels", "tidewater.example", None, "daniel", "buying@tidewater.example", "gold", "CUST-00431"),
    ("acc_1004", "Cedar & Finch", "cedarfinch.example", None, "daniel", "hello@cedarfinch.example", "silver", None),
    ("acc_1005", "Lantern Books", "lanternbooks.example", "07LMNOP4567Q1Z8", "sofia", "orders@lanternbooks.example", "bronze", None),
    ("acc_1006", "Halcyon Clinics", "halcyon.example", None, "sofia", "stores@halcyon.example", "gold", "CUST-00460"),
    ("acc_1007", "Ironbark Cycles", "ironbark.example", None, "priya", "workshop@ironbark.example", "bronze", None),
    ("acc_1008", "Saffron Table", "saffrontable.example", "33GHIJK7890M1Z4", "daniel", "kitchen@saffrontable.example", "silver", None),
    ("acc_1009", "Pinecrest Schools", "pinecrest.example", None, "sofia", "admin@pinecrest.example", "gold", "CUST-00489"),
    ("acc_1010", "Quarry Lane Studio", "quarrylane.example", None, "priya", "studio@quarrylane.example", "bronze", None),
]  # fmt: skip

# number, name, tax ID, billing email
_CUSTOMERS = [
    ("CUST-00412", "BLUEPEAK OUTDOORS PVT LTD", "29ABCDE1234F1Z5", "accounts@bluepeak.example"),
    ("CUST-00418", "MARIGOLD RETAIL LLP", "27PQRSX9876L1Z2", "ap@marigoldretail.example"),
    ("CUST-00431", "TIDEWATER HOTELS & RESORTS", "", "finance@tidewater.example"),
    ("CUST-00437", "CEDAR AND FINCH LTD", "", "billing@cedarfinch.example"),
    ("CUST-00445", "LANTERN BOOK CO", "07LMNOP4567Q1Z8", "ledger@lanternbook.example"),
    ("CUST-00460", "HALCYON CLINICS", "", "ap@halcyon.example"),
    ("CUST-00466", "IRON BARK CYCLE WORKS", "", "ibcw@postbox.example"),
    ("CUST-00473", "SAFFRON TABLE", "33GHIJK7890M1Z4", "ap@saffrontable.example"),
    ("CUST-00489", "PINECREST SCHOOL TRUST", "", "bursar@pinecrest.example"),
    ("CUST-00502", "NORTHGATE LOGISTICS", "", "ops@northgate.example"),
]

_STOCK = {
    "BTL-750": ("Insulated bottle 750 ml", 1240, 300, "14"),
    "LBL-A6": ("Shelf label A6, pack of 50", 85, 200, "6"),
    "TWL-HOT": ("Hotel bath towel, white", 0, 400, "21"),
    "CHR-STK": ("Stacking chair, oak", 62, 40, "35"),
    "NTB-A5": ("Notebook A5, ruled", 5300, 1000, "9"),
}

# number, customer, status, days from today to the promised and expected dates, value, lines
_ORDERS = [
    ("SO-88041", "CUST-00412", "OPEN", -6, 5, 84000, [("BTL-750", 120)]),
    ("SO-88044", "CUST-00418", "OPEN", -3, 4, 31500, [("LBL-A6", 90)]),
    ("SO-88052", "CUST-00431", "OPEN", -9, 12, 264000, [("TWL-HOT", 800)]),
    ("SO-88057", "CUST-00437", "OPEN", 4, 4, 58200, [("CHR-STK", 12)]),
    ("SO-88060", "CUST-00445", "SHIPPED", -2, -2, 12900, [("NTB-A5", 300)]),
    ("SO-88063", "CUST-00460", "OPEN", 6, 6, 97000, [("BTL-750", 140)]),
    ("SO-88066", "CUST-00466", "OPEN", -1, 2, 18600, [("BTL-750", 24)]),
    ("SO-88070", "CUST-00473", "SHIPPED", -4, -4, 43300, [("CHR-STK", 8)]),
    ("SO-88071", "CUST-00489", "OPEN", -5, 9, 148500, [("CHR-STK", 60), ("NTB-A5", 900)]),
    ("SO-88075", "CUST-00502", "OPEN", -7, 3, 22400, [("LBL-A6", 60)]),
    ("SO-88079", "CUST-00412", "OPEN", 10, 10, 36000, [("BTL-750", 50)]),
    ("SO-88082", "CUST-00431", "OPEN", -2, 12, 91000, [("TWL-HOT", 260)]),
    ("SO-88085", "CUST-00460", "CANCELLED", -8, -8, 15000, [("NTB-A5", 350)]),
    ("SO-88090", "CUST-00473", "OPEN", 2, 2, 27400, [("CHR-STK", 5)]),
]


def accounts() -> list[dict]:
    fields = ("id", "name", "website", "tax_id", "owner", "contact_email", "tier", "erp_reference")
    rows = [dict(zip(fields, row, strict=True)) for row in _ACCOUNTS]
    for row in rows:
        name, email = OWNERS[row["owner"]]
        row["owner"] = {"name": name, "email": email}
        row["notes"] = []
    return rows


def customers() -> list[dict]:
    fields = ("CustomerNo", "Name", "VatNo", "BillingEmail")
    return [dict(zip(fields, row, strict=True)) for row in _CUSTOMERS]


def german_date(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).strftime("%d.%m.%Y")


def orders() -> list[dict]:
    names = {row[0]: row[1] for row in _CUSTOMERS}
    return [
        {
            "OrderNo": number,
            "CustomerNo": customer,
            "CustomerName": names[customer],
            "Status": status,
            "PromisedDate": german_date(promised),
            "ExpectedDate": german_date(expected),
            "NetValue": f"{value:,.2f}",
            "Currency": "INR",
            "Lines": [{"Sku": sku, "Qty": qty, "Text": _STOCK[sku][0]} for sku, qty in lines],
        }
        for number, customer, status, promised, expected, value, lines in _ORDERS
    ]


def stock() -> dict[str, dict]:
    return {
        sku: {"Sku": sku, "Text": text, "OnHand": on_hand, "ReorderPoint": point, "LeadDays": lead}
        for sku, (text, on_hand, point, lead) in _STOCK.items()
    }
