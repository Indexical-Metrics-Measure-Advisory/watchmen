import asyncio
import logging

logger = logging.getLogger("event_loop_helper")


def run(async_func):
    try:
        run_with_running_loop(async_func)
    except RuntimeError:
        run_with_new_loop(async_func)

def run_with_running_loop(async_func):
    loop = asyncio.get_running_loop()
    task = loop.create_task(async_func)
    fut = asyncio.gather(task)
    fut.add_done_callback(_safe_future_callback)


def run_with_new_loop(async_func):
    asyncio.run(async_func)


def _safe_future_callback(fut: asyncio.Future):
    try:
        fut.result()
    except asyncio.CancelledError:
        logger.warning("task cancelled")
    except Exception:
        logger.exception("task failed")