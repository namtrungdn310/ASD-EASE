"""A cancelled ASGI task must still join its worker-owned DB transaction."""
import asyncio
import logging

logger = logging.getLogger(__name__)


async def owned_worker(function, *args, **kwargs):
    work = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError as cancellation:
        # Cancelling to_thread does not stop the OS thread. Returning before it
        # closes Session can leak a writer past lifespan/engine.dispose().
        while not work.done():
            try:
                await asyncio.shield(work)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if not work.cancelled():
            try:
                work.result()
            except Exception:
                logger.exception('Worker DB kết thúc với lỗi trong lúc đóng tác vụ')
        raise cancellation
