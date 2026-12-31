# Design notes

## Where the approval check lives

The agent, its prompt and the model can all be wrong. So the check sits at the last point before the
outside world: the MCP tool server. A write tool needs the ID of a `tool_calls` row in the request
metadata, and refuses unless that row is `approved`, names the same tool, and has exactly the same
arguments. If a person edits an email before approving it, the edited arguments are the approved
ones.

Tools carry MCP's `readOnlyHint`. The agent treats anything without it as a write, so a new tool
that forgets the hint gets an approval step rather than skipping one.

## The graph

`think` asks the planner, `look` runs reads in parallel, `propose` stores the writes and interrupts,
`act` runs what was approved. LangGraph repeats an interrupted node from its beginning, which is why
proposing and acting are separate nodes: nothing with an outside effect sits in a node that can
repeat.

Decisions are stored in the database, not in the graph's resume value. Several people can decide at
once, and a resume that arrives without all decisions simply waits again.

## Not sending twice

A worker can die after the mail system accepted a message and before the result was saved. The run is
picked up again and the call is repeated with the proposal's ID as `Idempotency-Key`, so the mail
system answers with the first result. `test_crash_after_sending_does_not_send_twice` does this.

This depends on the other system honouring the key. For one that does not, the connector would have
to search for the message before sending again.

## Work hand-over

The API writes the run to the database and puts its ID on a Redis stream. A consumer group gives it
to one worker, which acknowledges it after the run has moved forward. If a worker dies, another one
claims the message after five minutes. The database lease decides who may work on a run, and workers
also look for unfinished runs once a minute, because a message can be lost while the database row
cannot.

## Tokens

CRM and ERP use client credentials. Mail and chat act for a person, so an admin signs in with the
authorization code flow and PKCE. Their refresh tokens work once: two refreshes at the same time
would lock the application out. A lock in the process and a row lock in PostgreSQL make the second
caller wait and find the new token. Tokens are encrypted before they are stored.

## Failure handling

| What happens | What we do |
| --- | --- |
| 401 | Get a new token and retry once. A second 401 is a real refusal |
| 429 | Wait as long as the system asks. This does not count as a failure |
| 5xx or timeout | Up to four attempts with random waits |
| 5 failures in a row | Pause that system for 30 seconds, then let one request try |
| 4xx | Report it. Repeating will not help |

A write without an idempotency key is a programming error and raises before any request.

## Matching customers

The ERP and the CRM share no ID. Rules run from strong to weak: the ERP number noted in the CRM, the
tax number, the web domain, then similar names. The first three count as certain. A similar name is
only a suggestion for a person to confirm, and the agent contacts nobody about it.

## Trust in incoming text

ERP events are signed with a timestamp and accepted once. An event becomes a question to the agent,
so only a well-formed order number is copied from it, never free text. Tool results are data as well:
the prompt says so, and whatever a manipulated result talks the model into still needs approval.

## Known limits

- One company per installation.
- The outside MCP endpoint accepts Switchyard session tokens. It is not a full OAuth authorization
  server, so clients that insist on discovering one cannot sign in by themselves.
- The breaker counts failures per system, not per endpoint.
