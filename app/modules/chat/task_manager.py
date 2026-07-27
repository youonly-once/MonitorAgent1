import asyncio
from typing import Dict, Optional


class TaskManager:

    def __init__(self):
        # thread_id -> asyncio.Task
        self.tasks: Dict[str, asyncio.Task] = {}

        # thread_id -> asyncio.Lock，每 thread 一把锁
        self.locks: Dict[str, asyncio.Lock] = {}

        # 保护 locks 字典本身（只在创建/查找锁时使用）
        self.manager_lock = asyncio.Lock()

    async def _get_thread_lock(self, thread_id: str) -> asyncio.Lock:
        """
        获取或创建指定 thread 的锁。

        Args:
            thread_id: 会话 ID。

        Returns:
            asyncio.Lock: 该 thread 的专属锁。
        """
        async with self.manager_lock:
            if thread_id not in self.locks:
                self.locks[thread_id] = asyncio.Lock()
            return self.locks[thread_id]

    async def register_task(
            self,
            thread_id: str,
            task: asyncio.Task
    ):
        """
        注册运行中的任务。

        使用 thread-specific 锁确保同一 thread 的任务操作串行化，
        不同 thread 之间的操作可以并行。

        Args:
            thread_id: 会话 ID。
            task: 当前运行的 asyncio.Task。
        """
        lock = await self._get_thread_lock(thread_id)
        old_task = None

        async with lock:
            old_task = self.tasks.pop(thread_id, None)
            self.tasks[thread_id] = task

        if old_task and not old_task.done():
            old_task.cancel()
            try:
                await old_task
            except asyncio.CancelledError:
                pass

    async def get_task(
            self,
            thread_id: str
    ) -> Optional[asyncio.Task]:
        """
        获取指定 thread 的当前任务。

        Args:
            thread_id: 会话 ID。

        Returns:
            Optional[asyncio.Task]: 当前任务，若不存在则返回 None。
        """
        lock = await self._get_thread_lock(thread_id)

        async with lock:
            return self.tasks.get(thread_id)

    async def remove_task(
            self,
            thread_id: str,
            task: asyncio.Task
    ):
        """
        删除指定 thread 的任务记录。

        仅当 tasks[thread_id] 与传入的 task 是同一对象时才移除，
        避免被新任务替换后误删新任务的记录。

        Args:
            thread_id: 会话 ID。
            task: 调用方持有的任务引用，用于身份比对。
        """
        lock = await self._get_thread_lock(thread_id)

        async with lock:
            if self.tasks.get(thread_id) is task:
                task = self.tasks.pop(thread_id, None)
                #如果是前端主动断开SSE，则会先执行finally
                if task and not task.done():
                    task.cancel()

        async with self.manager_lock:
            # 仅当该 thread 已无活跃任务时才清理锁
            if thread_id not in self.tasks:
                self.locks.pop(thread_id, None)

    async def cancel_task(self, thread_id: str) -> bool:
        """
        取消指定 thread 的当前任务。

        使用 thread-specific 锁确保原子性，不同 thread 的取消操作互不影响。

        Args:
            thread_id: 会话 ID。

        Returns:
            bool: 是否成功找到并取消了任务。
        """
        lock = await self._get_thread_lock(thread_id)
        task = None

        async with lock:
            task = self.tasks.pop(thread_id, None)

        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return True

        return False
