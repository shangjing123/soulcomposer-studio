from celery import Celery
from app.config import Settings


def make_celery(settings: Settings) -> Celery:
    app = Celery("soulcomposer", broker=settings.redis_url, backend=settings.redis_url)
    app.conf.update(task_serializer="json", result_serializer="json", accept_content=["json"],
                    worker_prefetch_multiplier=1, broker_connection_retry_on_startup=True,
                    task_track_started=True, task_time_limit=600)
    return app


celery_app = make_celery(Settings())


@celery_app.task(name="soulcomposer.generate")
def generate(task_id: str):
    from app.services.jobs import run_job
    run_job(Settings(), task_id)
