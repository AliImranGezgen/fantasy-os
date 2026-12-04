"""Enqueue one bounded, side-effect-free heartbeat and verify a real worker handles it."""
import time
from rq.job import Job
from rq.serializers import JSONSerializer
from app.jobs import enqueue_heartbeat, get_redis

job = Job.fetch(enqueue_heartbeat(), connection=get_redis(), serializer=JSONSerializer)
for _ in range(30):
    if job.is_finished:
        assert job.return_value() == {"status": "ok"}
        print("Worker heartbeat passed.")
        break
    if job.is_failed:
        raise SystemExit("Worker heartbeat failed; inspect worker logs.")
    time.sleep(1)
    job.refresh()
else:
    raise SystemExit("Worker did not complete the heartbeat within 30 seconds.")
