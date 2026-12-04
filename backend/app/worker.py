from rq import Worker
from rq.serializers import JSONSerializer

from app.jobs import get_queue, get_redis
from app.logging_config import configure_logging

if __name__ == "__main__":
    configure_logging()
    Worker([get_queue()], connection=get_redis(), serializer=JSONSerializer).work()
