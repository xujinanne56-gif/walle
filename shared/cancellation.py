"""A scope owns one session or reply's asynchronous work, including cleanup."""

import asyncio


class CancellationScope:
    def __init__(self):
        self._tasks = set()
        self._closing = None

    @property
    def cancelled(self):
        return self._closing is not None

    def spawn(self, coroutine):
        if self.cancelled:
            coroutine.close()
            raise asyncio.CancelledError
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def cancel(self):
        """Called by the owner, outside the scope. Concurrent callers await the same drain."""
        if not self.cancelled:
            tasks = tuple(self._tasks)
            for task in tasks:
                task.cancel()
            self._closing = asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.shield(self._closing)
