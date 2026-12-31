"""The company's systems as MCP tools.

The agent reaches other systems only through this server, and so can any other MCP client. Every
tool says whether it reads or writes. A write runs only if the call carries the ID of a proposal
that a person approved with exactly these arguments; the check is here, at the last point before
the outside world, and not in the agent.
"""

from collections.abc import Callable
from functools import wraps
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from app import matching
from app.connectors import crm, erp, messages
from app.connectors.errors import ConnectorError
from app.connectors.http import current_tool_call
from app.db import session
from app.models import ToolCall

CALL_META = "switchyard/tool-call"
SYSTEM = {
    "find_accounts": "crm",
    "match_customers": "crm",
    "list_orders": "erp",
    "list_delayed_orders": "erp",
    "check_stock": "erp",
    "add_account_note": "crm",
    "send_email": "mail",
    "post_message": "chat",
}
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True)


class NotApproved(ConnectorError):
    pass


def _register(server: MCPServer, annotations: ToolAnnotations) -> Callable:
    """Add a tool. The server hides the text of unknown exceptions from clients, so the ones that
    are written for people are passed on as tool errors."""

    def add(tool: Callable) -> Callable:
        @wraps(tool)
        async def run(*args, **kwargs):
            try:
                return await tool(*args, **kwargs)
            except ConnectorError as error:
                raise ToolError(str(error)) from error

        return server.tool(annotations=annotations)(run)

    return add


def _call_id(ctx: Context) -> str | None:
    meta = ctx.request_context.meta or {}
    value = meta.get(CALL_META) if isinstance(meta, dict) else getattr(meta, CALL_META, None)
    current_tool_call.set(value)
    return value


async def _approved(ctx: Context, tool: str, arguments: dict) -> str:
    """Return the key for this write, or refuse. The key makes a repeat harmless downstream."""
    call_id = _call_id(ctx)
    async with session() as db:
        row = await db.get(ToolCall, call_id) if call_id else None
    if row is None or row.status != "approved" or row.tool != tool or row.arguments != arguments:
        raise NotApproved("This action has not been approved by a person")
    return row.id


def _add_read_tools(server: MCPServer) -> None:
    @_register(server, READ)
    async def find_accounts(
        ctx: Context,
        query: Annotated[str, Field(description="Part of the company name, or empty for all")] = "",
    ) -> dict[str, Any]:
        """Find customer accounts in the CRM, with the account manager's name and email."""
        _call_id(ctx)
        accounts = await crm.find_accounts(query)
        return {"accounts": [account.model_dump() for account in accounts]}

    @_register(server, READ)
    async def match_customers(
        ctx: Context,
        customer_numbers: Annotated[list[str], Field(description="ERP numbers, like CUST-00412")],
    ) -> dict[str, Any]:
        """Find the CRM account and account manager for ERP customer numbers.

        The ERP and CRM share no ID. Use `matched` freely. Entries in `needs_confirmation` are only
        a guess: report them to the user and do not contact anyone about them.
        """
        _call_id(ctx)
        accounts = {account.id: account for account in await crm.find_accounts()}
        rows = {row.customer_no: row for row in await matching.refresh()}
        matched, unsure = [], []
        for number in dict.fromkeys(customer_numbers):
            row = rows.get(number)
            account = accounts.get(row.account_id) if row and row.account_id else None
            if account and row.status in ("certain", "confirmed"):
                matched.append({"customer_number": number, "account": account.model_dump()})
            else:
                unsure.append(
                    {
                        "customer_number": number,
                        "customer_name": row.customer_name if row else None,
                        "possible_account": row.account_name if row else None,
                    }
                )
        return {"matched": matched, "needs_confirmation": unsure}

    @_register(server, READ)
    async def list_orders(
        ctx: Context,
        customer_number: Annotated[str, Field(description="ERP number, or empty for all")] = "",
        status: Annotated[str, Field(description="open, shipped, cancelled or empty")] = "",
    ) -> dict[str, Any]:
        """List sales orders from the ERP."""
        _call_id(ctx)
        orders = await erp.list_orders(status, customer_number)
        return {"orders": [order.model_dump(mode="json") for order in orders]}

    @_register(server, READ)
    async def list_delayed_orders(
        ctx: Context,
        min_days_late: Annotated[int, Field(ge=1, description="Ignore shorter delays")] = 1,
    ) -> dict[str, Any]:
        """List open orders that will arrive after the promised date, most delayed first."""
        _call_id(ctx)
        orders = [o for o in await erp.list_orders("open") if o.days_late >= min_days_late]
        orders.sort(key=lambda order: -order.days_late)
        return {"orders": [order.model_dump(mode="json") for order in orders]}

    @_register(server, READ)
    async def check_stock(
        ctx: Context, sku: Annotated[str, Field(description="Item code, like BTL-750")]
    ) -> dict[str, Any]:
        """Look up stock on hand, reorder point and supplier lead time for one item."""
        _call_id(ctx)
        return (await erp.get_stock(sku)).model_dump()


def _add_write_tools(server: MCPServer) -> None:
    @_register(server, WRITE)
    async def send_email(ctx: Context, to: str, subject: str, body: str) -> dict[str, Any]:
        """Send an email to one person. A person approves it first."""
        arguments = {"to": to, "subject": subject, "body": body}
        return await messages.send_email(
            **arguments, key=await _approved(ctx, "send_email", arguments)
        )

    @_register(server, WRITE)
    async def post_message(ctx: Context, channel: str, text: str) -> dict[str, Any]:
        """Post to a chat channel, such as #sales. A person approves it first."""
        arguments = {"channel": channel, "text": text}
        return await messages.post_message(
            **arguments, key=await _approved(ctx, "post_message", arguments)
        )

    @_register(server, WRITE)
    async def add_account_note(ctx: Context, account_id: str, text: str) -> dict[str, Any]:
        """Add a note to a CRM account. A person approves it first."""
        arguments = {"account_id": account_id, "text": text}
        return await crm.add_note(
            **arguments, key=await _approved(ctx, "add_account_note", arguments)
        )


def build_server(writes: bool = True, **options) -> MCPServer:
    server = MCPServer("switchyard", title="Switchyard", version="0.1.0", **options)
    _add_read_tools(server)
    if writes:
        _add_write_tools(server)
    return server
