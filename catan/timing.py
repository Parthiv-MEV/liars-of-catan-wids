"""Run a player's code with a time limit."""

from __future__ import annotations

import queue
import threading
import time


class Call:
    """Code that runs when its result is needed, without a time limit."""

    def __init__(self, function):
        self._function = function
        self.seconds = 0.0

    def result(self):
        start = time.perf_counter()
        try:
            return self._function()
        finally:
            self.seconds = time.perf_counter() - start


class TimedCall(Call):
    """Code running in a worker thread."""

    def __init__(self, function, limit: float):
        super().__init__(function)
        self._limit = limit
        self._started = time.perf_counter()
        self._done = threading.Event()
        self._value = self._error = None

    def run(self) -> None:
        start = time.perf_counter()
        try:
            self._value = self._function()
        except BaseException as e:  # also SystemExit: an agent must not stop the game
            self._error = e if isinstance(e, Exception) else RuntimeError(f"{type(e).__name__}: {e}")
        self.seconds = time.perf_counter() - start
        self._done.set()

    def result(self):
        remaining = self._started + self._limit - time.perf_counter()
        if not self._done.wait(max(0, remaining)):
            self.seconds = self._limit
            raise TimeoutError(f"no answer within {self._limit:g} seconds")
        if self._error:
            raise self._error
        return self._value


class Busy(Call):
    """Stands for a call that can't start because the agent is still stuck in an earlier one."""

    def __init__(self):
        super().__init__(None)

    def result(self):
        raise TimeoutError("still busy with an earlier decision that ran out of time")


class Worker:
    """One background thread per agent.

    Python can't stop a running thread. If an agent gets stuck, the game goes on without
    it, and the agent rejoins if it ever finishes.
    """

    def __init__(self, name: str):
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._last: TimedCall | None = None
        threading.Thread(target=self._loop, name=f"agent {name}", daemon=True).start()

    def start(self, function, limit: float) -> Call:
        if self._last and not self._last._done.is_set():
            return Busy()
        self._last = TimedCall(function, limit)
        self._jobs.put(self._last)
        return self._last

    def close(self) -> None:
        self._jobs.put(None)

    def _loop(self) -> None:
        while (call := self._jobs.get()) is not None:
            call.run()
