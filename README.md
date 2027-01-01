# Switchyard

An agent that works across a company's CRM, ERP, mail and chat. Ask it in one sentence, for example:

> Find customers whose orders are delayed and notify the account manager

It looks up the delayed orders in the ERP, works out which CRM account and account manager each one
belongs to, drafts the emails, and waits. Nothing is sent or changed until a person approves it.

![A run drawn as a line map, with an email waiting for approval](docs/run.png)

Each system has its own line on the map. A solid branch is a finished call, a dashed one is an
action that still needs a decision, and every stop opens to show the HTTP requests behind it.

## Run it

With Docker:

```bash
docker compose up --build
```

Open http://localhost:3100.

1. Sign in as **Asha** (admin) and connect Mail and Chat on the Connections page.
2. Ask the question above. Marcus (approver) and Asha can approve, Leela can only ask.
3. Back on Connections, set the ERP to "Rate limited" or "Down" and ask again.
4. Press "Delay order SO-88063" to see a signed ERP event start a run by itself.

Without Docker you need [uv](https://docs.astral.sh/uv/) and Node 22. This uses SQLite and runs the
agent inside the API process. Use three terminals:

```bash
cd sandbox && uv sync && uv run uvicorn app.main:app --port 8200
```

```bash
cd backend && uv sync
uv run python -m app.prestart    # migrate
uv run python -m app.seed        # demo accounts
uv run uvicorn app.main:app --port 8100
```

```bash
cd frontend && npm install && npm run dev -- --port 3100
```

### The connected systems are simulated

`sandbox/` is a separate service that stands in for the four systems. It has what makes integration
work hard: two OAuth flows, tokens that expire, refresh tokens that work once, cursor and numbered
paging, German dates, rate limits, outages, and customers with no shared ID. No real email or chat
message leaves your machine.

### Choosing the model

With no credential, an **offline planner** handles a few kinds of request (delayed orders, stock,
customer overview) with fixed rules. It uses the same tools, approvals and history. A
language model lets you ask anything in your own words.

To use DeepSeek, create a key at [platform.deepseek.com](https://platform.deepseek.com/api_keys),
copy `.env.example` to `.env` and put the key in `DEEPSEEK_API_KEY`. Docker Compose and a local start
both read that file, and it is ignored by Git. The model is `deepseek-flash`; set
`SWITCHYARD_DEEPSEEK_MODEL=deepseek-v4-pro` for the larger one.

Claude Opus 5.6 is the alternative: leave the DeepSeek key empty and set `ANTHROPIC_API_KEY` in the
environment. It needs 30-day data retention on the account, and a request that a safety classifier
declines is retried on a fallback model.

Costs are counted at DeepSeek's peak prices, so the real bill is the same or lower. Both paths are covered by tests that replace the server. Neither has been run against the live API in this repository.

## How it works

```mermaid
flowchart LR
    web[Next.js] --> api[FastAPI]
    erpHook[Signed ERP event] --> api
    api -- run ID --> redis[(Redis Streams)]
    redis --> worker[Worker<br/>LangGraph agent]
    worker -- MCP --> tools[Tool server<br/>checks approval]
    outside[Other MCP clients] -- read only --> tools
    tools --> client[HTTP client<br/>tokens, retries, breaker]
    client --> crm[CRM] & erp[ERP] & mail[Mail] & chat[Chat]
    api & worker --> pg[(PostgreSQL)]
```

Worth a look, with the reasons in [docs/architecture.md](docs/architecture.md):

- **Approval is enforced in the tool server**, not in the agent. A write runs only with the ID of a
  proposal that was approved with exactly those arguments.
- **A crash cannot send an email twice.** The proposal ID is also the idempotency key.
- **Uncertain matches are never acted on.** "Iron Bark Cycle Works" may be "Ironbark Cycles", so the
  agent asks for confirmation.
- **Outages end in an answer**, not a hung run.

### Use the tools from another MCP client

The read-only tools are served at `http://localhost:8100/mcp`. Send a session token as a bearer
token. Write tools are not offered there.

## Tests

```bash
cd backend  && uv run pytest
cd frontend && npm test && npm run lint && npm run typecheck
python scripts/smoke.py          # against a running stack
```

The backend tests run the real sandbox in memory, including both OAuth flows. CI runs them on SQLite
and PostgreSQL, then starts the full stack in Docker and runs the smoke check.

## Layout

| Folder | Content |
| --- | --- |
| `backend/app/connectors` | OAuth, HTTP client, one module per system |
| `backend/app/tools.py` | MCP tool server and the approval check |
| `backend/app/agent` | LangGraph graph, planners, run lifecycle |
| `backend/app/api` | REST endpoints and the webhook |
| `sandbox` | The simulated CRM, ERP, mail and chat |
| `frontend` | Next.js interface |

Before using it for real: set `SWITCHYARD_ENVIRONMENT=production`, `SWITCHYARD_JWT_SECRET` and
`SWITCHYARD_TOKEN_KEY`, create accounts with `python -m app.add_user`, and adapt the modules in `connectors/` to the APIs of
your own systems.
