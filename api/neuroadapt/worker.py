from os import environ

from redis import Redis
from rq import Queue, Worker


def job_queue() -> Queue:
    return Queue("documents", connection=Redis.from_url(environ["REDIS_URL"]))


if __name__ == "__main__":
    queue = job_queue()
    Worker([queue], connection=queue.connection).work()
