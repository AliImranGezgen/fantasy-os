from rq import Worker
from rq.serializers import JSONSerializer

from app.jobs import get_queue, get_redis
from app.logging_config import configure_logging


class FantasyWorker(Worker):
    def run_maintenance_tasks(self) -> None:
        super().run_maintenance_tasks()  # type: ignore[no-untyped-call]
        # Do not let work horses inherit a live connection from the parent.
        import logging

        from sqlalchemy.exc import SQLAlchemyError

        from app.db import get_engine, session_factory
        from app.speech.service import expire

        try:
            with session_factory() as db:
                expire(db)
        except SQLAlchemyError:
            logging.getLogger("fantasy.worker").warning("audio_expiry_unavailable")
        finally:
            get_engine().dispose()


if __name__ == "__main__":
    configure_logging()
    FantasyWorker([get_queue()], connection=get_redis(), serializer=JSONSerializer).work()
