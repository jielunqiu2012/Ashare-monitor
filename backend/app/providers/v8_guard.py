"""py_mini_racer（V8）非线程安全：AKShare 的新浪/同花顺/日历接口都会用到它。
并发使用会让进程段错误（exit 139）。这里给 MiniRacer 的全部方法加一把全局可重入锁。"""

from __future__ import annotations

import threading

_LOCK = threading.RLock()
_installed = False
_METHODS = ("__init__", "__del__", "close", "call", "eval", "execute", "eval_cancelable", "low_memory_notification")


def install() -> None:
    global _installed
    if _installed:
        return
    try:
        from py_mini_racer import MiniRacer
    except Exception:
        _installed = True
        return

    def wrap(fn):
        def inner(*a, **kw):
            with _LOCK:
                return fn(*a, **kw)

        inner.__name__ = getattr(fn, "__name__", "wrapped")
        return inner

    for name in _METHODS:
        fn = getattr(MiniRacer, name, None)
        if callable(fn):
            setattr(MiniRacer, name, wrap(fn))
    _installed = True
