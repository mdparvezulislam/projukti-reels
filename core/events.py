"""In-process job-change notifications enabling realtime SSE streaming."""

from __future__ import annotations

import asyncio


class JobEventHub:
    """Thread-safe asyncio signal fired whenever any job row changes.

    The worker runs inside ``asyncio.to_thread`` so DB writes happen on worker
    threads; ``notify`` marshals the event back onto the event-loop thread via
    ``call_soon_threadsafe``, keeping the SSE consumer simple and race-free.
    """

    def __init__(self) -> None:
        self._event = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._bound = False

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self._loop = loop or asyncio.get_running_loop()
        self._bound = True

    def notify(self) -> None:
        """Signal listeners (safe to call from any thread)."""
        loop = self._loop
        if loop is None or not loop.is_running():
            try:
                self._event.set()
            except (RuntimeError, Exception):
                pass
            return
        try:
            loop.call_soon_threadsafe(self._event.set)
        except (RuntimeError, Exception):
            pass

    async def wait_and_reset(self) -> None:
        """Wait for one (or more) changes, then clear so the next wait blocks."""
        await self._event.wait()
        self._event.clear()


job_events = JobEventHub()