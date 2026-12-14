"""Celery application and beat schedule."""

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery("ai_job_hunter", broker=settings.redis_url, backend=settings.redis_url, include=["app.tasks.jobs"])
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Africa/Casablanca",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=60 * 30,
    result_expires=3600,
    task_always_eager=settings.run_tasks_inline,
    beat_schedule={
        "discovery-cycle": {
            "task": "app.tasks.jobs.discovery_cycle",
            "schedule": crontab(minute=7, hour=f"*/{max(1, settings.discovery_interval_hours)}"),
        },
        "daily-digest": {"task": "app.tasks.jobs.daily_digests", "schedule": crontab(minute=0, hour=8)},
        "send-approved": {"task": "app.tasks.jobs.send_approved", "schedule": crontab(minute="*/10")},
        "excel-sync": {"task": "app.tasks.jobs.sync_all_workbooks", "schedule": crontab(minute=30, hour="*/3")},
        "retention-cleanup": {"task": "app.tasks.jobs.retention_cleanup", "schedule": crontab(minute=15, hour=3)},
    },
)
