"""Thread-safe event bus with runtime debug metrics."""

from __future__ import annotations

import inspect
import asyncio
import threading
import time
import uuid
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .debug_log import DebugLogger


@dataclass(frozen=True)
class Event:
    topic: str
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = ""
    timestamp: float = field(default_factory=time.time)
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    sequence: int = 0


Subscriber = Callable[[Event], Any]


class EventBus:
    """Synchronous pub/sub bus for voice, camera, NLP, agents, and UI."""

    def __init__(self, history_limit: int = 500, slow_subscriber_ms: float = 50.0, enable_async_delivery: bool = False, queue_size: int = 500) -> None:
        self._async_delivery = enable_async_delivery
        self._queue_limit = max(1, queue_size)
        self._delivery_task = None
        self._delivery_queue = None
        self._lock = threading.RLock()
        self._history: deque[Event] = deque(maxlen=history_limit)
        self._subscribers: dict[str, list[Subscriber]] = defaultdict(list)
        self._state: dict[str, Any] = {}
        self._sequence = 0
        self._published_count = 0
        self._subscriber_error_count = 0
        self._dropped_events = 0
        self._history_limit = history_limit
        self._slow_subscriber_ms = slow_subscriber_ms
        self._event_times: deque[float] = deque(maxlen=5000)
        self._topic_counts: dict[str, int] = defaultdict(int)
        self._slow_subscribers: deque[dict[str, Any]] = deque(maxlen=50)
        self._subscriber_latency: dict[str, dict[str, Any]] = {}
        self._log = DebugLogger("event_bus")
        self._log.started(history_limit=history_limit)

    def subscribe(self, topic: str, callback: Subscriber) -> Callable[[], None]:
        with self._lock:
            if callback in self._subscribers[topic]:
                self._log.event("duplicate_listener", topic=topic, subscriber=self._callback_label(callback))
            self._subscribers[topic].append(callback)

        def unsubscribe() -> None:
            with self._lock:
                callbacks = self._subscribers.get(topic, [])
                if callback in callbacks:
                    callbacks.remove(callback)

        return unsubscribe

    def publish(self, topic: str, payload: dict[str, Any] | None = None, source: str = "") -> Event:
        with self._lock:
            self._sequence += 1
            event = Event(topic=topic, payload=payload or {}, source=source, sequence=self._sequence)
            if len(self._history) == self._history_limit:
                self._dropped_events += 1
            self._history.append(event)
            self._published_count += 1
            self._topic_counts[topic] += 1
            self._event_times.append(event.timestamp)
            callbacks = self._matching_callbacks_locked(topic)
        self._log.received(topic=topic, source=source, sequence=event.sequence)
        if self._async_delivery:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop is not None:
                if self._delivery_task is None or self._delivery_task.done():
                    self._delivery_queue = asyncio.Queue(maxsize=self._queue_limit)
                    self._delivery_task = loop.create_task(self._consume())
                try:
                    self._delivery_queue.put_nowait((event, callbacks))
                except asyncio.QueueFull:
                    self._dropped_events += 1
                return event
        for callback in callbacks:
            self._deliver(callback, event)
        return event

    def set_state(self, key: str, value: Any, source: str = "") -> None:
        with self._lock:
            self._state[key] = value
        self.publish(f"state.{key}", {"key": key, "value": value}, source=source)

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._state.get(key, default)

    def state_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    async def shutdown(self) -> None:
        if self._delivery_task is not None:
            self._delivery_task.cancel()
            await asyncio.gather(self._delivery_task, return_exceptions=True)
            self._delivery_task = None
            self._delivery_queue = None

    async def _consume(self):
        while True:
            event, callbacks = await self._delivery_queue.get()
            try:
                for callback in callbacks:
                    try:
                        result = callback(event)
                        if inspect.isawaitable(result):
                            await result
                    except Exception as exc:
                        self._subscriber_error_count += 1
                        self._log.error(exc, topic=event.topic)
            finally:
                self._delivery_queue.task_done()

    def metrics(self):
        return {**self.stats(), "async_delivery_enabled": self._async_delivery,
                "dropped_count": self._dropped_events}

    def history(self, limit: int = 100, topic_prefix: str | None = None) -> list[Event]:
        with self._lock:
            events = list(self._history)
        if topic_prefix:
            events = [event for event in events if event.topic.startswith(topic_prefix)]
        return events[-limit:]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "published_count": self._published_count,
                "subscriber_error_count": self._subscriber_error_count,
                "events_per_sec": self._events_per_sec_locked(),
                "queue_size": len(self._history),
                "history_limit": self._history_limit,
                "dropped_events": self._dropped_events,
                "subscriber_count": sum(len(items) for items in self._subscribers.values()),
                "topic_counts": dict(self._topic_counts),
                "duplicate_listeners": self._duplicate_listeners_locked(),
                "slow_subscribers": list(self._slow_subscribers),
                "subscriber_latency": dict(self._subscriber_latency),
            }

    def _deliver(self, callback: Subscriber, event: Event) -> None:
        started = time.perf_counter()
        label = self._callback_label(callback)
        try:
            result = callback(event)
            if inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                self._subscriber_error_count += 1
                self._log.error("async subscriber returned awaitable to sync bus", topic=event.topic, subscriber=label)
        except Exception as exc:
            self._subscriber_error_count += 1
            self._log.error(exc, topic=event.topic, subscriber=label)
        finally:
            latency_ms = (time.perf_counter() - started) * 1000
            with self._lock:
                stats = self._subscriber_latency.setdefault(
                    label,
                    {"count": 0, "avg_ms": 0.0, "max_ms": 0.0, "last_ms": 0.0},
                )
                stats["count"] += 1
                stats["last_ms"] = round(latency_ms, 3)
                stats["max_ms"] = round(max(float(stats["max_ms"]), latency_ms), 3)
                stats["avg_ms"] = round(float(stats["avg_ms"]) + ((latency_ms - float(stats["avg_ms"])) / stats["count"]), 3)
                if latency_ms >= self._slow_subscriber_ms:
                    self._slow_subscribers.append(
                        {
                            "topic": event.topic,
                            "subscriber": label,
                            "latency_ms": round(latency_ms, 3),
                            "timestamp": time.time(),
                        }
                    )

    def _matching_callbacks_locked(self, topic: str) -> list[Subscriber]:
        callbacks = list(self._subscribers.get("*", []))
        callbacks.extend(self._subscribers.get(topic, []))
        for pattern, items in self._subscribers.items():
            if pattern.endswith(".*") and topic.startswith(pattern[:-1]):
                callbacks.extend(items)
        return callbacks

    def _duplicate_listeners_locked(self) -> list[dict[str, Any]]:
        duplicates = []
        for topic, callbacks in self._subscribers.items():
            for label, count in Counter(self._callback_label(callback) for callback in callbacks).items():
                if count > 1:
                    duplicates.append({"topic": topic, "subscriber": label, "count": count})
        return duplicates

    def _events_per_sec_locked(self) -> float:
        now = time.time()
        while self._event_times and self._event_times[0] < now - 60:
            self._event_times.popleft()
        return round(sum(1 for stamp in self._event_times if stamp >= now - 1), 3)

    @staticmethod
    def _callback_label(callback: Subscriber) -> str:
        module = getattr(callback, "__module__", callback.__class__.__module__)
        qualname = getattr(callback, "__qualname__", callback.__class__.__qualname__)
        return f"{module}.{qualname}"


__all__ = ["Event", "EventBus"]
