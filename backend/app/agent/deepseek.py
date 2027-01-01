"""DeepSeek, through the OpenAI client that its documentation recommends.

The history of a run is kept in one format for every provider. `to_chat` turns it into DeepSeek's.
DeepSeek wants its own reasoning back on later turns, so that is kept in the history as well.
"""

import json

import openai
from mcp_types import Tool

from app.agent.planner import SYSTEM, PlannerUnavailable, ToolRequest, Turn

# USD per million tokens: input, input read from the cache, output. These are the peak prices.
# Outside peak hours DeepSeek charges half, so the real bill is never higher than what we count.
PRICES = {
    "deepseek-flash": (0.30, 0.006, 1.20),
    "deepseek-v4-pro": (1.32, 0.044, 3.96),
}
PROBLEMS = {
    401: "DeepSeek does not accept the API key",
    402: "The DeepSeek account has no credit left",
    429: "DeepSeek gets too many requests at the moment",
}


def cost(model: str, usage) -> float:
    fresh, cached, written = PRICES.get(model, PRICES["deepseek-v4-pro"])
    hits = getattr(usage, "prompt_cache_hit_tokens", None) or 0
    total = (usage.prompt_tokens - hits) * fresh + hits * cached
    return (total + usage.completion_tokens * written) / 1_000_000


def _text(blocks: list[dict]) -> str:
    return "\n".join(block["text"] for block in blocks if block["type"] == "text")


def to_chat(messages: list[dict]) -> list[dict]:
    chat = [{"role": "system", "content": SYSTEM}]
    for message in messages:
        if message["role"] == "assistant":
            turn = {"role": "assistant", "content": _text(message["content"])}
            thought = [b["text"] for b in message["content"] if b["type"] == "reasoning"]
            calls = [b for b in message["content"] if b["type"] == "tool_use"]
            if thought:
                turn["reasoning_content"] = thought[0]
            if calls:
                turn["tool_calls"] = [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {"name": call["name"], "arguments": json.dumps(call["input"])},
                    }
                    for call in calls
                ]
            chat.append(turn)
        elif isinstance(message["content"], str):
            chat.append({"role": "user", "content": message["content"]})
        else:
            for result in message["content"]:
                failed = "Error: " if result.get("is_error") else ""
                chat.append(
                    {
                        "role": "tool",
                        "tool_call_id": result["tool_use_id"],
                        "content": failed + result["content"],
                    }
                )
    return chat


def _arguments(call) -> dict:
    try:
        arguments = json.loads(call.function.arguments or "{}")
    except ValueError:
        arguments = None
    if not isinstance(arguments, dict):
        raise PlannerUnavailable("The model made a tool call that cannot be read")
    return arguments


class DeepSeekPlanner:
    def __init__(self, key: str, model: str, effort: str) -> None:
        if not key:  # the client would look for an OpenAI key instead and send that
            raise RuntimeError("Set DEEPSEEK_API_KEY to use DeepSeek")
        self._model, self._effort = model, effort
        self._client = openai.AsyncOpenAI(
            api_key=key, base_url="https://api.deepseek.com", timeout=180.0
        )

    async def next(self, messages: list[dict], tools: list[Tool]) -> Turn:
        definitions = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.input_schema,
                },
            }
            for tool in sorted(tools, key=lambda tool: tool.name)  # a stable order keeps the cache
        ]
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                max_tokens=32_000,
                messages=to_chat(messages),
                tools=definitions,
                reasoning_effort=self._effort,
            )
        except openai.APIStatusError as error:
            reason = PROBLEMS.get(
                error.status_code, f"The model refused the request: {error.message}"
            )
            raise PlannerUnavailable(reason) from error
        except openai.APIConnectionError as error:
            raise PlannerUnavailable("The model could not be reached") from error

        [choice] = response.choices
        # Tool calls count only when the model stopped to make them; anything else is unfinished.
        if choice.finish_reason not in ("stop", "tool_calls"):
            raise PlannerUnavailable(f"The model stopped early ({choice.finish_reason})")
        text = (choice.message.content or "").strip()
        requests = [
            ToolRequest(call.id, call.function.name, _arguments(call))
            for call in choice.message.tool_calls or []
        ]
        if not text and not requests:
            raise PlannerUnavailable("The model gave an empty answer")
        content = [{"type": "text", "text": text}] if text else []
        if thought := getattr(choice.message, "reasoning_content", None):
            content.insert(0, {"type": "reasoning", "text": thought})
        content += [
            {"type": "tool_use", "id": r.id, "name": r.name, "input": r.arguments} for r in requests
        ]
        return Turn(
            content=content,
            text=text,
            requests=requests,
            model=self._model,
            input_tokens=response.usage.prompt_tokens,
            output_tokens=response.usage.completion_tokens,
            cost_usd=cost(self._model, response.usage),
        )
