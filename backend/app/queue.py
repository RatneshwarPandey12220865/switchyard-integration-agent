"""Hands runs to workers over Redis Streams, or to a background task when Redis is not set.

A consumer group gives each message to one worker. A worker acknowledges after the run has moved
forward, so a message from a worker that died stays pending, and another worker claims it.
"""

import asyncio
import logging
import os
import socket
from time import monotonic

from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.agent.runner import LEASE, advance, unfinished_runs
from app.config import get_settings

log = logging.getLogger(__name__)
STREAM, GROUP = "switchyard:runs", "workers"
SWEEP_SECONDS = 60
BLOCK_MS = 5000
# Must be longer than BLOCK_MS. The client gives up after 5 seconds by default, which would race
# with a quiet queue and look like a broken connection.
SOCKET_TIMEOUT_SECONDS = 30
_tasks: set[asyncio.Task] = set()
_redis: Redis | None = None


def connect() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(
            get_settings().redis_url,
            decode_responses=True,
            socket_timeout=SOCKET_TIMEOUT_SECONDS,
        )
    return _redis


async def dispatch(run_id: str) -> None:
    if get_settings().redis_url:
        await connect().xadd(STREAM, {"run_id": run_id}, maxlen=10_000, approximate=True)
        return
    task = asyncio.create_task(advance(run_id))
    _tasks.add(task)  # keep a reference, or the task may be collected while it runs
    task.add_done_callback(_tasks.discard)


async def settle() -> None:
    """Wait for background runs. Used by tests and on shutdown."""
    while _tasks:
        await asyncio.gather(*_tasks, return_exceptions=True)


async def ensure_group(redis: Redis) -> None:
    try:
        await redis.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as error:
        if "BUSYGROUP" not in str(error):
            raise


async def take(redis: Redis, worker: str, block_ms: int = BLOCK_MS) -> list[tuple[str, dict]]:
    """Messages to work on: first those another worker left behind, then new ones."""
    idle = int(LEASE.total_seconds() * 1000)
    _, abandoned, *_ = await redis.xautoclaim(STREAM, GROUP, worker, idle, count=1)
    if abandoned:
        return abandoned
    fresh = await redis.xreadgroup(GROUP, worker, {STREAM: ">"}, count=1, block=block_ms)
    return fresh[0][1] if fresh else []


async def work(redis: Redis, worker: str, block_ms: int = BLOCK_MS) -> int:
    messages = await take(redis, worker, block_ms)
    for message_id, fields in messages:
        await advance(fields["run_id"])
        await redis.xack(STREAM, GROUP, message_id)
    return len(messages)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    redis = connect()
    await ensure_group(redis)
    worker = f"{socket.gethostname()}-{os.getpid()}"
    log.info("Worker %s is ready", worker)
    swept = -SWEEP_SECONDS
    while True:
        try:
            # The database has the last word on what is unfinished. This finds runs whose message
            # was lost, or was claimed while the dead worker's lease still had time left.
            if monotonic() - swept > SWEEP_SECONDS:
                for run_id in await unfinished_runs():
                    await advance(run_id)
                swept = monotonic()
            await work(redis, worker)
        except (RedisConnectionError, RedisTimeoutError, OSError):
            log.warning("Redis is not reachable, trying again in 2 seconds")
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
