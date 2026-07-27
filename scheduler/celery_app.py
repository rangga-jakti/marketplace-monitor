from celery import Celery
from celery.schedules import crontab
from datetime import datetime, timedelta
from loguru import logger

from config.settings import config

# Initialize Celery
celery_app = Celery(
    "marketplace_monitor",
    broker=config.CELERY_BROKER_URL,
    backend=config.CELERY_RESULT_BACKEND,
    include=["scheduler.tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Jakarta",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        # Scrape all active products every hour
        "scrape-all-products": {
            "task": "scheduler.tasks.scrape_all_active_products",
            "schedule": crontab(minute=0),  # Every hour at :00
        },
        # Send daily price report at 8 AM WIB
        "daily-price-report": {
            "task": "scheduler.tasks.send_daily_report",
            "schedule": crontab(hour=8, minute=0),
        },
        # Clean up old price history (keep 90 days)
        "cleanup-old-history": {
            "task": "scheduler.tasks.cleanup_old_history",
            "schedule": crontab(hour=2, minute=0),  # 2 AM daily
        },
    }
)
