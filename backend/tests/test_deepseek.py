import json

import httpx2
import pytest

from app.agent import planner, runner
from app.agent.deepseek import DeepSeekPlanner
from app.config import Settings, get_settings
from tests.test_agent import ask, checkpoints, decide, look  # noqa: F401


def completion(text="", calls=(), finish_reason=None):
    """`calls` holds pairs of a tool name and its arguments, as a dict or as raw text."""
    message = {"role": "assistant", "content": text, "reasoning_content": "Let me see."}
    if calls:
        message["tool_calls"] = [
            {
                "id": f"{name}-{number}",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments),
                },
            }
            for number, (name, arguments) in enumerate(calls)
        ]
    reason = finish_reason or ("tool_calls" if calls else "stop")
    return {
        "id": "1",
        "object": "chat.completion",
        "created": 0,
        "model": "deepseek-flash",
        "choices": [{"index": 0, "finish_reason": reason, "message": message}],
        "usage": {
            "prompt_tokens": 3000,
            "completion_tokens": 500,
            "total_tokens": 3500,
            "prompt_cache_hit_tokens": 1000,
            "prompt_cache_miss_tokens": 2000,
        },
    }


@pytest.fixture
def server():
    """The real client, talking to a stand-in for DeepSeek. An answer can be a function of the
    request, a completion, or an HTTP status."""
    made, answers, sent = DeepSeekPlanner("not-a-key", "deepseek-flash", "high"), [], []

    def serve(request):
        assert request.url == "https://api.deepseek.com/chat/completions"
        assert request.headers["authorization"] == "Bearer not-a-key"
        sent.append(json.loads(request.content))
        answer = answers.pop(0)
        if isinstance(answer, int):
            return httpx2.Response(answer, json={"error": {"message": "no"}})
        return httpx2.Response(200, json=answer(sent[-1]) if callable(answer) else answer)

    made._client = made._client.with_options(
        max_retries=0, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(serve))
    )
    return made, answers, sent


@pytest.fixture
def made(server, monkeypatch):
    monkeypatch.setattr(runner, "get_planner", lambda: server[0])
    return server


MAIL = {"to": "sofia.lindqvist@northline.example", "subject": "Late", "body": "SO-1 is late."}


async def test_reads_then_an_approved_mail(made, connected):
    _, answers, sent = made
    answers += [
        completion("Looking.", [("list_delayed_orders", {"min_days_late": 1}), ("nonsense", {})]),
        completion(calls=[("send_email", MAIL)]),
        completion("One mail went out."),
    ]
    run_id = await ask("Who should know about late orders?")
    run, _ = await look(run_id)
    assert run.status == "waiting" and connected.mails == []

    await decide(run_id)
    run, calls = await look(run_id)
    assert (run.status, run.answer) == ("succeeded", "One mail went out."), run.error
    assert [mail["subject"] for mail in connected.mails] == ["Late"]
    assert [call.status for call in calls] == ["done", "done"]
    assert run.model == "deepseek-flash"
    assert (run.input_tokens, run.output_tokens) == (9000, 1500)
    assert run.cost_usd == pytest.approx(3 * 0.001206)

    names = [tool["function"]["name"] for tool in sent[0]["tools"]]
    assert "send_email" in names and names == sorted(names)
    _, question, turn, orders, unknown, *_ = sent[-1]["messages"]
    assert question["role"] == "user"
    assert turn["content"] == "Looking."
    assert turn["reasoning_content"] == "Let me see."  # DeepSeek refuses the request without it
    assert [c["id"] for c in turn["tool_calls"]] == [
        orders["tool_call_id"],
        unknown["tool_call_id"],
    ]
    assert "orders" in json.loads(orders["content"])
    assert unknown["content"] == "Error: There is no tool called nonsense"


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        (completion("The limit is", finish_reason="length"), "length"),
        (completion("The limit is", finish_reason="content_filter"), "content_filter"),
        (completion(calls=[("list_delayed_orders", '{"query": ')]), "cannot be read"),
        (completion(calls=[("list_delayed_orders", "[1]")]), "cannot be read"),
        (completion("  "), "empty answer"),
        (401, "does not accept the API key"),
        (402, "no credit left"),
        (429, "too many requests"),
        (422, "refused the request"),
    ],
)
async def test_unusable_answers(made, sandbox, answer, words):
    made[1].append(answer)
    run, calls = await look(await ask("Anything"))
    assert run.status == "failed" and calls == []
    assert words in run.error


def test_choice_of_provider(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "SWITCHYARD_LLM_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    assert Settings(_env_file=None).provider == "offline"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    assert Settings(_env_file=None).provider == "claude"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-hidden")
    settings = Settings(_env_file=None)
    assert settings.provider == "deepseek"
    assert "sk-hidden" not in repr(settings)

    get_settings.cache_clear()
    planner.get_planner.cache_clear()
    assert isinstance(planner.get_planner(), DeepSeekPlanner)
    assert planner.planner_name() == "deepseek-flash"
    monkeypatch.undo()
    get_settings.cache_clear()
    planner.get_planner.cache_clear()


def test_an_openai_key_is_never_sent_to_deepseek(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "for-somebody-else")
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        DeepSeekPlanner("", "deepseek-flash", "high")
