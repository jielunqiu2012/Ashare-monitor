import logging
import signal
import sys
import threading
import time
from datetime import datetime, timezone

from app.config import LOG_LEVEL
from app.db import SessionLocal
from app.models import Heartbeat
from app.providers import runtime
from app.services import jobs
from app.services.common import provider_status_hook

logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
log = logging.getLogger("worker")
_stop = threading.Event()


def heartbeat_loop():
    while not _stop.is_set():
        try:
            with SessionLocal() as s:
                s.merge(Heartbeat(name="worker", beat_at=datetime.now(timezone.utc)))
                s.commit()
        except Exception as e:  # noqa: BLE001
            log.warning("heartbeat failed: %s", e)
        _stop.wait(10)


def job_loop():
    while not _stop.is_set():
        try:
            jid = jobs.claim_next()
            if jid:
                log.info("job %s start", jid)
                jobs.run_job(jid)
                log.info("job %s end", jid)
                continue
        except Exception as e:  # noqa: BLE001
            log.exception("job loop error: %s", e)
        _stop.wait(2)


def main():
    runtime.set_status_hook(provider_status_hook)
    n = jobs.recover_interrupted()
    if n:
        log.warning("%d 个运行中的任务因 worker 重启被标记失败", n)
    jobs.prune_old_jobs()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: (log.info("signal received, stopping"), _stop.set()))
    threading.Thread(target=heartbeat_loop, daemon=True).start()
    threading.Thread(target=job_loop, daemon=True).start()
    log.info("worker started")
    while not _stop.is_set():
        time.sleep(1)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
