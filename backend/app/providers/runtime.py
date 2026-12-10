"""供应商调用运行时：节流、重试退避、超时、TTL 缓存、错误分类、同花顺串行。"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FTimeout

from app.providers.base import ProviderError, SchemaError

log = logging.getLogger("provider")

_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="prov")
MIN_INTERVAL = {"sina": 0.3, "tencent": 0.3, "ths": 1.0, "eastmoney": 1.0, "exchange": 0.5, "legu": 0.5}
_last: dict[str, float] = {}
_lock = threading.Lock()
_cache: dict[tuple, tuple[float, object]] = {}
_SERIAL = {"ths": threading.Lock()}
_status_hook = None


def set_status_hook(fn) -> None:
    """fn(group, endpoint, ok, rows, error_kind, error_msg)，由服务层注入，写 provider_status。"""
    global _status_hook
    _status_hook = fn


def classify(e: Exception) -> str:
    s = f"{type(e).__name__} {e}".lower()
    if isinstance(e, SchemaError):
        return "schema"
    if "429" in s or "too many" in s or "频繁" in s or "rate" in s:
        return "rate_limited"
    if "timeout" in s or "timed out" in s or isinstance(e, FTimeout):
        return "timeout"
    if any(k in s for k in ("connection", "ssl", "resolve", "remote", "reset", "network", "max retries")):
        return "network"
    return "error"


def _throttle(group: str) -> None:
    gap = MIN_INTERVAL.get(group, 0.3)
    with _lock:
        now = time.monotonic()
        wait = _last.get(group, 0) + gap - now
        _last[group] = max(now, _last.get(group, 0) + gap)
    if wait > 0:
        time.sleep(wait)


def fetch(group: str, endpoint: str, fn, *, timeout: float = 60, retries: int = 2, backoff: float = 2.0, ttl: float = 0):
    key = (endpoint, getattr(fn, "__qualname__", ""), str(getattr(fn, "args", "")))
    if ttl:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    last: Exception | None = None
    serial = _SERIAL.get(group)
    for attempt in range(retries + 1):
        if serial:
            serial.acquire()
        try:
            _throttle(group)
            fut = _POOL.submit(fn)
            res = fut.result(timeout=timeout)
            rows = len(res) if hasattr(res, "__len__") else None
            if _status_hook:
                _status_hook(group, endpoint, True, rows, None, None)
            if ttl:
                _cache[key] = (time.time(), res)
            return res
        except ProviderError as e:
            last = e
            if isinstance(e, SchemaError):
                break
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("%s attempt %d failed: %s", endpoint, attempt + 1, e)
        finally:
            if serial:
                serial.release()
        if attempt < retries:
            time.sleep(backoff * (2**attempt))
    kind = classify(last)  # type: ignore[arg-type]
    if _status_hook:
        _status_hook(group, endpoint, False, None, kind, str(last)[:500])
    if isinstance(last, ProviderError):
        raise last
    raise ProviderError(endpoint, kind, str(last)[:300])
