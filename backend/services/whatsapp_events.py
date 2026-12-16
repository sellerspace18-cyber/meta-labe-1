"""Thread-safe in-memory broadcaster for WhatsApp Web server-sent events."""

import asyncio
import threading
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class _Subscriber:
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[dict[str, Any]]


_subscribers: set[_Subscriber] = set()
_subscribers_lock = threading.Lock()


def subscribe() -> asyncio.Queue[dict[str, Any]]:
    subscriber = _Subscriber(
        loop=asyncio.get_running_loop(),
        queue=asyncio.Queue(maxsize=100),
    )
    with _subscribers_lock:
        _subscribers.add(subscriber)
    return subscriber.queue


def unsubscribe(queue: asyncio.Queue[dict[str, Any]]) -> None:
    with _subscribers_lock:
        _subscribers.difference_update(
            [
                subscriber
                for subscriber in _subscribers
                if subscriber.queue is queue
            ]
        )


def publish_event(event_type: str, data: dict[str, Any]) -> None:
    event = {"event_type": event_type, "data": data}
    with _subscribers_lock:
        subscribers = tuple(_subscribers)

    for subscriber in subscribers:
        def enqueue(target: _Subscriber = subscriber) -> None:
            if target.queue.full():
                try:
                    target.queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            target.queue.put_nowait(event)

        try:
            subscriber.loop.call_soon_threadsafe(enqueue)
        except RuntimeError:
            unsubscribe(subscriber.queue)
