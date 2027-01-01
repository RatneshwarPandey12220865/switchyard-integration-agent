"""A planner that follows fixed recipes, so the product works without an API key.

It recognises three kinds of request by keywords: delayed orders (optionally telling the account
managers), stock of an item, and an overview of one customer. It uses the same tools, approvals and
history as a language model and looks at earlier tool results to decide what comes next.
"""

import json
import re
from collections import defaultdict

from mcp_types import Tool

from app.agent.planner import ToolRequest, Turn

HELP = (
    "I am running without a language model, so I only know a few requests. Try: "
    '"Find customers whose orders are delayed and notify the account manager", '
    '"How much stock do we have of TWL-HOT?" or "Give me an overview of Tidewater Hotels". '
    "Set DEEPSEEK_API_KEY to ask anything."
)


def _results(messages: list[dict]) -> dict[str, list[dict]]:
    """Tool results so far, by tool name."""
    names, found = {}, defaultdict(list)
    for message in messages:
        if isinstance(message["content"], str):
            continue
        for block in message["content"]:
            if block["type"] == "tool_use":
                names[block["id"]] = block["name"]
            elif block["type"] == "tool_result":
                try:
                    content = json.loads(block["content"])
                except ValueError:
                    content = {}
                error = block["content"] if block.get("is_error") else None
                found[names[block["tool_use_id"]]].append({"error": error, "data": content})
    return found


def _money(order: dict) -> str:
    return f"{order['currency']} {order['value']:,.0f}"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


class OfflinePlanner:
    async def next(self, messages: list[dict], tools: list[Tool]) -> Turn:
        question = messages[0]["content"]
        done = _results(messages)
        failed = [item["error"] for items in done.values() for item in items if item["error"]]
        reads = (
            "list_delayed_orders",
            "match_customers",
            "check_stock",
            "find_accounts",
            "list_orders",
        )
        if any(item["error"] for name in reads for item in done.get(name, [])):
            return self._answer(f"I had to stop. {failed[0].rstrip('.')}.")

        text = question.lower()
        sku = re.search(r"\b[A-Z]{3}-[A-Z0-9]{2,4}\b", question)
        if re.search(r"delay|late\b|overdue", text):
            return self._delayed(question, done, len(messages))
        if sku and re.search(r"stock|inventory|how many|left", text):
            return self._stock(sku.group(), done, len(messages))
        overview = re.search(
            r"(?:overview of|tell me about|status of|orders (?:for|of|from))\s+(.+)", question, re.I
        )
        if overview:
            name = re.sub(r"[?.!]+$", "", overview.group(1)).strip()
            return self._customer(name, done, len(messages))
        return self._answer(HELP)

    def _answer(self, text: str) -> Turn:
        return Turn([{"type": "text", "text": text}], text, model="offline-planner")

    def _use(self, text: str, turn: int, *calls: tuple[str, dict]) -> Turn:
        requests = [
            ToolRequest(f"offline_{turn}_{index}", name, arguments)
            for index, (name, arguments) in enumerate(calls)
        ]
        content = [{"type": "text", "text": text}] + [
            {"type": "tool_use", "id": r.id, "name": r.name, "input": r.arguments} for r in requests
        ]
        return Turn(content, text, requests, model="offline-planner")

    def _delayed(self, question: str, done: dict, turn: int) -> Turn:
        if "list_delayed_orders" not in done:
            days = re.search(r"(\d+)\s*(?:or more\s*)?days?", question)
            order = re.search(r"\bSO-\d+\b", question)
            least = int(days.group(1)) if days and not order else 1
            return self._use(
                "Looking for delayed orders in the ERP.",
                turn,
                ("list_delayed_orders", {"min_days_late": max(1, least)}),
            )
        orders = done["list_delayed_orders"][0]["data"]["orders"]
        only = re.search(r"\bSO-\d+\b", question)
        if only:
            orders = [order for order in orders if order["number"] == only.group()]
        if not orders:
            return self._answer("No open orders are delayed.")
        if "match_customers" not in done:
            numbers = list(dict.fromkeys(order["customer_number"] for order in orders))
            return self._use(
                f"{_plural(len(orders), 'order')} delayed. Finding the customers in the CRM.",
                turn,
                ("match_customers", {"customer_numbers": numbers}),
            )
        matches = done["match_customers"][0]["data"]
        accounts = {item["customer_number"]: item["account"] for item in matches["matched"]}
        known = [order for order in orders if order["customer_number"] in accounts]
        wants_action = re.search(
            r"notify|tell|email|inform|let .* know|message|post", question, re.I
        )
        acted = done.get("send_email", []) + done.get("post_message", [])
        if wants_action and known and not acted:
            channel = re.search(r"#[\w-]+", question)
            calls = self._notices(known, accounts, channel.group() if channel else None)
            return self._use("These are the messages I would send.", turn, *calls)
        return self._answer(self._summary(orders, accounts, matches, done))

    def _notices(self, orders, accounts, channel) -> list[tuple[str, dict]]:
        by_manager, by_account = defaultdict(list), defaultdict(list)
        for order in orders:
            account = accounts[order["customer_number"]]
            by_manager[account["manager_email"], account["manager_name"]].append((account, order))
            by_account[account["id"]].append(order)

        def line(account, order):
            return (
                f"- {account['name']}: order {order['number']} ({_money(order)}) was promised for "
                f"{order['promised']} and is now expected on {order['expected']}, "
                f"{_plural(order['days_late'], 'day')} late"
            )

        if channel:
            rows = [line(accounts[order["customer_number"]], order) for order in orders]
            return [
                (
                    "post_message",
                    {"channel": channel, "text": "Delayed orders:\n" + "\n".join(rows)},
                )
            ]
        calls = []
        for (email, name), items in by_manager.items():
            body = (
                f"Hi {name.split()[0]},\n\nThese orders for your customers are running late:\n\n"
                + "\n".join(line(*item) for item in items)
                + "\n\nPlease let the customers know."
            )
            subject = f"{_plural(len(items), 'delayed order')} for your customers"
            calls.append(("send_email", {"to": email, "subject": subject, "body": body}))
        for account_id, items in by_account.items():
            numbers = ", ".join(order["number"] for order in items)
            word = "order" if len(items) == 1 else "orders"
            note = f"Account manager told about delayed {word} {numbers}."
            calls.append(("add_account_note", {"account_id": account_id, "text": note}))
        return calls

    def _summary(self, orders, accounts, matches, done) -> str:
        total = sum(order["value"] for order in orders)
        parts = [
            f"{_plural(len(orders), 'open order')} worth {orders[0]['currency']} {total:,.0f} "
            f"{'is' if len(orders) == 1 else 'are'} delayed. The longest delay is "
            f"{_plural(orders[0]['days_late'], 'day')}, on {orders[0]['number']} "
            f"for {orders[0]['customer_name'].title()}."
        ]
        for tool, noun in (
            ("send_email", "email"),
            ("post_message", "chat message"),
            ("add_account_note", "CRM note"),
        ):
            results = done.get(tool, [])
            sent = sum(1 for item in results if not item["error"])
            declined = len(results) - sent
            if sent:
                verb = "added" if tool == "add_account_note" else "went out"
                parts.append(f"{_plural(sent, noun)} {verb}.")
            if declined:
                reason = next(item["error"] for item in results if item["error"])
                parts.append(f"{_plural(declined, noun)} did not: {reason.rstrip('.')}.")
        unsure = matches["needs_confirmation"]
        if unsure:
            names = " and ".join(str(item["customer_name"]).title() for item in unsure)
            parts.append(
                f"I did not contact anyone about {names}, because the CRM account is not certain. "
                "Confirm the match on the Matches page."
            )
        return " ".join(parts)

    def _stock(self, sku: str, done: dict, turn: int) -> Turn:
        if "check_stock" not in done:
            return self._use(f"Checking {sku} in the ERP.", turn, ("check_stock", {"sku": sku}))
        item = done["check_stock"][0]["data"]
        text = f"{item['on_hand']:,} of {item['description']} ({item['sku']}) are in stock."
        if item["on_hand"] < item["reorder_point"]:
            text += (
                f" That is under the reorder point of {item['reorder_point']:,}, and the supplier "
                f"needs {item['lead_days']} days."
            )
        return self._answer(text)

    def _customer(self, name: str, done: dict, turn: int) -> Turn:
        if "find_accounts" not in done:
            return self._use(
                f"Looking up {name}.", turn, ("find_accounts", {"query": name}), ("list_orders", {})
            )
        accounts = done["find_accounts"][0]["data"]["accounts"]
        if not accounts:
            return self._answer(f"The CRM has no account called {name}.")
        account = accounts[0]
        orders = done["list_orders"][0]["data"]["orders"]
        if "match_customers" not in done:
            numbers = list(dict.fromkeys(order["customer_number"] for order in orders))
            return self._use(
                "Finding the same company in the ERP.",
                turn,
                ("match_customers", {"customer_numbers": numbers}),
            )
        matched = done["match_customers"][0]["data"]["matched"]
        numbers = {m["customer_number"] for m in matched if m["account"]["id"] == account["id"]}
        theirs = [order for order in orders if order["customer_number"] in numbers]
        text = (
            f"{account['name']} is a {account['tier']} customer looked after by "
            f"{account['manager_name']}."
        )
        if not theirs:
            return self._answer(f"{text} I found no ERP orders that certainly belong to them.")
        listed = "; ".join(
            f"{o['number']} {o['status']}, {_money(o)}"
            + (f", {_plural(o['days_late'], 'day')} late" if o["days_late"] else "")
            for o in theirs
        )
        return self._answer(f"{text} {_plural(len(theirs), 'order')}: {listed}.")
