#Responsible for scheduling daily appointment and vehicle inspection reminder jobs

import asyncio
import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from src.core.config import settings
import src.db.models  # noqa: F401
from src.notifications import service

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler(timezone=ZoneInfo(settings.workshop_timezone))

async def run_daily_reminders() -> None:
    appointment_count = await service.send_upcoming_appointment_reminders()
    inspection_count = await service.send_upcoming_inspection_reminders()
    logger.info("Daily reminders completed: %d appointment reminders, %d inspection reminders.", appointment_count, inspection_count)

def start_scheduler() -> None:
    if scheduler.running:
        return

    scheduler.add_job(
        run_daily_reminders,
        trigger=CronTrigger(hour=settings.reminder_hour, minute=0),
        id="daily_workshop_reminders",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Reminder scheduler started (daily at %02d:00 %s).", settings.reminder_hour, settings.workshop_timezone)

def shutdown_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Reminder scheduler stopped.")

async def _run_standalone() -> None:
    start_scheduler()
    stop_event = asyncio.Event()
    await stop_event.wait()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run_standalone())