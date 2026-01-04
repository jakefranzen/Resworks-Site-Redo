"""
Scheduler for AI Email Agent

This module handles the scheduled execution of the email agent:
- 7:30 AM PST: Morning email processing
- 12:30 PM PST: Afternoon email processing

Uses APScheduler for reliable, cron-like scheduling that:
- Survives daylight saving time changes
- Handles timezone conversions properly
- Can be extended with additional triggers

Scheduling Concepts:
-------------------
- Trigger: When a job should run (cron, interval, date)
- Job: A function to execute on schedule
- Executor: How jobs are run (thread pool, process pool)
- Job Store: Where pending jobs are stored (memory, database)

For this agent, we use:
- CronTrigger: Run at specific times (7:30 AM, 12:30 PM)
- ThreadPoolExecutor: Run jobs in background threads
- MemoryJobStore: Keep jobs in memory (restart-safe enough for local use)
"""

import asyncio
from datetime import datetime
from typing import Callable, Optional, Any
import pytz

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, JobEvent


class EmailAgentScheduler:
    """
    Scheduler for the email agent's processing jobs.

    Handles both scheduled runs (7:30 AM, 12:30 PM) and
    manual triggers for testing.

    Usage:
        scheduler = EmailAgentScheduler(
            timezone="America/Los_Angeles",
            morning_time="07:30",
            afternoon_time="12:30"
        )

        # Set up the job to run
        scheduler.set_job(process_emails_function)

        # Start the scheduler
        scheduler.start()

        # Or run manually now
        scheduler.run_now()
    """

    def __init__(
        self,
        timezone: str = "America/Los_Angeles",
        morning_time: str = "07:30",
        afternoon_time: str = "12:30",
        use_async: bool = True
    ):
        """
        Initialize the scheduler.

        Args:
            timezone: Timezone for schedule times (e.g., "America/Los_Angeles")
            morning_time: Morning run time in "HH:MM" format
            afternoon_time: Afternoon run time in "HH:MM" format
            use_async: Use async scheduler (for async job functions)
        """
        self.timezone = pytz.timezone(timezone)
        self.morning_time = morning_time
        self.afternoon_time = afternoon_time
        self.use_async = use_async

        # Parse times
        self.morning_hour, self.morning_minute = map(int, morning_time.split(":"))
        self.afternoon_hour, self.afternoon_minute = map(int, afternoon_time.split(":"))

        # Create scheduler
        if use_async:
            self._scheduler = AsyncIOScheduler(timezone=self.timezone)
        else:
            self._scheduler = BackgroundScheduler(timezone=self.timezone)

        # Job function to execute
        self._job_func: Optional[Callable] = None
        self._job_args: tuple = ()
        self._job_kwargs: dict = {}

        # Event listeners for logging
        self._scheduler.add_listener(
            self._on_job_executed,
            EVENT_JOB_EXECUTED
        )
        self._scheduler.add_listener(
            self._on_job_error,
            EVENT_JOB_ERROR
        )

    def set_job(
        self,
        func: Callable,
        *args,
        **kwargs
    ) -> None:
        """
        Set the job function to execute on schedule.

        Args:
            func: The function to run (can be async)
            *args: Positional arguments for the function
            **kwargs: Keyword arguments for the function

        This function will be called at the scheduled times.
        """
        self._job_func = func
        self._job_args = args
        self._job_kwargs = kwargs

    def start(self) -> None:
        """
        Start the scheduler with both morning and afternoon jobs.

        Jobs will run at the configured times each day.
        The scheduler runs in the background.
        """
        if self._job_func is None:
            raise ValueError("No job function set. Call set_job() first.")

        # Add morning job
        self._scheduler.add_job(
            self._run_job,
            CronTrigger(
                hour=self.morning_hour,
                minute=self.morning_minute,
                timezone=self.timezone
            ),
            id="morning_run",
            name="Morning Email Processing",
            replace_existing=True
        )

        # Add afternoon job
        self._scheduler.add_job(
            self._run_job,
            CronTrigger(
                hour=self.afternoon_hour,
                minute=self.afternoon_minute,
                timezone=self.timezone
            ),
            id="afternoon_run",
            name="Afternoon Email Processing",
            replace_existing=True
        )

        self._scheduler.start()

        print(f"⏰ Scheduler started ({self.timezone})")
        print(f"   Morning:   {self.morning_time}")
        print(f"   Afternoon: {self.afternoon_time}")
        print(f"   Next run:  {self._get_next_run_time()}")

    def stop(self) -> None:
        """
        Stop the scheduler gracefully.
        """
        self._scheduler.shutdown(wait=True)
        print("⏰ Scheduler stopped")

    async def run_now(self) -> Any:
        """
        Run the job immediately (for testing or manual triggers).

        Returns:
            The result of the job function
        """
        if self._job_func is None:
            raise ValueError("No job function set. Call set_job() first.")

        print(f"🏃 Running job manually at {datetime.now(self.timezone).strftime('%I:%M %p')}")

        return await self._run_job()

    async def _run_job(self) -> Any:
        """
        Execute the configured job function.

        Handles both sync and async functions.
        """
        if self._job_func is None:
            return None

        print(f"\n{'='*50}")
        print(f"📧 Email Agent Running - {datetime.now(self.timezone).strftime('%I:%M %p %Z')}")
        print(f"{'='*50}")

        try:
            if asyncio.iscoroutinefunction(self._job_func):
                result = await self._job_func(*self._job_args, **self._job_kwargs)
            else:
                result = self._job_func(*self._job_args, **self._job_kwargs)

            print(f"{'='*50}")
            print(f"✅ Job completed successfully")
            print(f"{'='*50}\n")

            return result

        except Exception as e:
            print(f"❌ Job failed: {e}")
            raise

    def _on_job_executed(self, event: JobEvent) -> None:
        """
        Callback when a job completes successfully.
        """
        job = self._scheduler.get_job(event.job_id)
        if job:
            print(f"📊 {job.name} completed")

    def _on_job_error(self, event: JobEvent) -> None:
        """
        Callback when a job fails with an error.
        """
        print(f"❌ Job {event.job_id} failed: {event.exception}")

    def _get_next_run_time(self) -> str:
        """
        Get the next scheduled run time.

        Returns:
            Formatted string of next run time
        """
        jobs = self._scheduler.get_jobs()
        if not jobs:
            return "No jobs scheduled"

        next_runs = [job.next_run_time for job in jobs if job.next_run_time]
        if not next_runs:
            return "No upcoming runs"

        next_run = min(next_runs)
        return next_run.strftime("%Y-%m-%d %I:%M %p %Z")

    def get_status(self) -> dict:
        """
        Get the current scheduler status.

        Returns:
            Dict with scheduler information
        """
        jobs = self._scheduler.get_jobs()

        return {
            "running": self._scheduler.running,
            "timezone": str(self.timezone),
            "schedule": {
                "morning": self.morning_time,
                "afternoon": self.afternoon_time
            },
            "jobs": [
                {
                    "id": job.id,
                    "name": job.name,
                    "next_run": job.next_run_time.isoformat() if job.next_run_time else None
                }
                for job in jobs
            ],
            "next_run": self._get_next_run_time()
        }


class SimpleScheduler:
    """
    A simpler synchronous scheduler for basic use cases.

    Use this if you don't need async support and want
    simpler code.

    Usage:
        scheduler = SimpleScheduler(timezone="America/Los_Angeles")
        scheduler.add_daily_job(my_function, "07:30")
        scheduler.add_daily_job(my_function, "12:30")
        scheduler.start()
    """

    def __init__(self, timezone: str = "America/Los_Angeles"):
        """
        Initialize the simple scheduler.

        Args:
            timezone: Timezone for schedule times
        """
        self.timezone = pytz.timezone(timezone)
        self._scheduler = BackgroundScheduler(timezone=self.timezone)

    def add_daily_job(
        self,
        func: Callable,
        time: str,
        job_id: Optional[str] = None
    ) -> str:
        """
        Add a job that runs daily at a specific time.

        Args:
            func: Function to run
            time: Time in "HH:MM" format
            job_id: Optional job ID (auto-generated if not provided)

        Returns:
            The job ID
        """
        hour, minute = map(int, time.split(":"))
        job_id = job_id or f"daily_{time.replace(':', '')}"

        self._scheduler.add_job(
            func,
            CronTrigger(hour=hour, minute=minute, timezone=self.timezone),
            id=job_id,
            replace_existing=True
        )

        return job_id

    def add_interval_job(
        self,
        func: Callable,
        minutes: int,
        job_id: Optional[str] = None
    ) -> str:
        """
        Add a job that runs every N minutes.

        Args:
            func: Function to run
            minutes: Interval in minutes
            job_id: Optional job ID

        Returns:
            The job ID
        """
        job_id = job_id or f"interval_{minutes}m"

        self._scheduler.add_job(
            func,
            IntervalTrigger(minutes=minutes),
            id=job_id,
            replace_existing=True
        )

        return job_id

    def start(self) -> None:
        """Start the scheduler."""
        self._scheduler.start()
        print(f"⏰ Scheduler started")

    def stop(self) -> None:
        """Stop the scheduler."""
        self._scheduler.shutdown()

    def run_job_now(self, job_id: str) -> None:
        """
        Run a specific job immediately.

        Args:
            job_id: The job to run
        """
        job = self._scheduler.get_job(job_id)
        if job:
            job.func()
        else:
            raise ValueError(f"Job not found: {job_id}")
