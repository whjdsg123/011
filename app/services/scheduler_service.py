import logging
from datetime import datetime
from threading import Lock
from flask import current_app

logger = logging.getLogger(__name__)

class SchedulerService:
    _instance = None
    _lock = Lock()
    _scheduler = None
    _initialized = False
    
    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            with cls._lock:
                if not cls._instance:
                    cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self, app=None):
        if not self._initialized:
            self._initialized = True
            self._jobs = {}
            self._job_id_counter = 0
            if app is not None:
                self.init_app(app)
    
    def init_app(self, app):
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            from apscheduler.triggers.cron import CronTrigger
            from apscheduler.triggers.interval import IntervalTrigger
            
            if self._scheduler is not None and self._scheduler.running:
                logger.info("Scheduler already running, stopping first...")
                self._scheduler.shutdown()
            
            self._scheduler = BackgroundScheduler(daemon=True)
            
            with app.app_context():
                self._setup_default_jobs()
            
            if not self._scheduler.running:
                self._scheduler.start()
                logger.info("Scheduler started successfully")
            
        except ImportError:
            logger.warning("APScheduler not installed. Scheduled tasks will not run.")
            self._scheduler = None
        except Exception as e:
            logger.error(f"Failed to initialize scheduler: {e}")
            self._scheduler = None
    
    def _setup_default_jobs(self):
        from app.services.notification_service import NotificationService
        from app.services.rectification_service import RectificationService
        from app.services.budget_service import BudgetService
        from app.services.reservation_service import ReservationService
        
        self.add_interval_job(
            func=self._check_and_send_notifications,
            minutes=30,
            id='check_notifications',
            name='检查并发送通知'
        )
        
        self.add_cron_job(
            func=self._check_overdue_rectifications,
            hour=9,
            minute=0,
            id='check_overdue_rectifications',
            name='检查逾期整改任务（每日9点）'
        )
        
        self.add_cron_job(
            func=self._check_budget_warnings,
            day_of_week=0,
            hour=10,
            minute=0,
            id='check_budget_warnings',
            name='检查预算预警（每周一10点）'
        )
        
        self.add_interval_job(
            func=self._send_reservation_reminders,
            minutes=15,
            id='send_reservation_reminders',
            name='发送预约提醒'
        )
        
        self.add_cron_job(
            func=self._check_training_expiry,
            hour=8,
            minute=30,
            id='check_training_expiry',
            name='检查培训到期（每日8:30）'
        )
    
    def add_interval_job(self, func, minutes=0, hours=0, days=0, id=None, name=None, **kwargs):
        if self._scheduler is None:
            logger.warning("Scheduler not initialized, cannot add job")
            return None
        
        from apscheduler.triggers.interval import IntervalTrigger
        
        job_id = id or f'job_{self._job_id_counter}'
        self._job_id_counter += 1
        
        trigger = IntervalTrigger(
            minutes=minutes,
            hours=hours,
            days=days,
            **kwargs
        )
        
        job = self._scheduler.add_job(
            func=func,
            trigger=trigger,
            id=job_id,
            name=name or job_id,
            replace_existing=True
        )
        
        self._jobs[job_id] = {
            'job': job,
            'func': func,
            'trigger': 'interval',
            'params': {'minutes': minutes, 'hours': hours, 'days': days}
        }
        
        logger.info(f"Added interval job: {job_id} ({name})")
        return job_id
    
    def add_cron_job(self, func, hour=None, minute=None, second=None,
                      day=None, day_of_week=None, month=None, year=None,
                      id=None, name=None):
        if self._scheduler is None:
            logger.warning("Scheduler not initialized, cannot add job")
            return None
        
        from apscheduler.triggers.cron import CronTrigger
        
        job_id = id or f'job_{self._job_id_counter}'
        self._job_id_counter += 1
        
        trigger_kwargs = {}
        if hour is not None:
            trigger_kwargs['hour'] = hour
        if minute is not None:
            trigger_kwargs['minute'] = minute
        if second is not None:
            trigger_kwargs['second'] = second
        if day is not None:
            trigger_kwargs['day'] = day
        if day_of_week is not None:
            trigger_kwargs['day_of_week'] = day_of_week
        if month is not None:
            trigger_kwargs['month'] = month
        if year is not None:
            trigger_kwargs['year'] = year
        
        trigger = CronTrigger(**trigger_kwargs)
        
        job = self._scheduler.add_job(
            func=func,
            trigger=trigger,
            id=job_id,
            name=name or job_id,
            replace_existing=True
        )
        
        self._jobs[job_id] = {
            'job': job,
            'func': func,
            'trigger': 'cron',
            'params': trigger_kwargs
        }
        
        logger.info(f"Added cron job: {job_id} ({name})")
        return job_id
    
    def remove_job(self, job_id):
        if self._scheduler is None:
            return False
        
        try:
            self._scheduler.remove_job(job_id)
            if job_id in self._jobs:
                del self._jobs[job_id]
            logger.info(f"Removed job: {job_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to remove job {job_id}: {e}")
            return False
    
    def get_jobs(self):
        if self._scheduler is None:
            return []
        
        jobs = []
        for job in self._scheduler.get_jobs():
            jobs.append({
                'id': job.id,
                'name': job.name,
                'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None,
                'trigger': str(job.trigger)
            })
        return jobs
    
    def run_job_now(self, job_id):
        if job_id not in self._jobs:
            logger.warning(f"Job not found: {job_id}")
            return False
        
        job_info = self._jobs[job_id]
        try:
            logger.info(f"Running job immediately: {job_id}")
            job_info['func']()
            return True
        except Exception as e:
            logger.error(f"Failed to run job {job_id}: {e}")
            return False
    
    def start(self):
        if self._scheduler and not self._scheduler.running:
            self._scheduler.start()
            logger.info("Scheduler started")
    
    def stop(self):
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown()
            logger.info("Scheduler stopped")
    
    def is_running(self):
        return self._scheduler is not None and self._scheduler.running
    
    @staticmethod
    def _check_and_send_notifications():
        try:
            from app import create_app, db
            from app.services.notification_service import NotificationService
            
            app = create_app()
            with app.app_context():
                logger.info(f"[{datetime.now()}] Running notification check...")
                NotificationService.check_and_send_expiry_notifications()
                db.session.commit()
                logger.info(f"[{datetime.now()}] Notification check completed")
        except Exception as e:
            logger.error(f"Error in _check_and_send_notifications: {e}")
    
    @staticmethod
    def _check_overdue_rectifications():
        try:
            from app import create_app, db
            from app.services.rectification_service import RectificationService
            
            app = create_app()
            with app.app_context():
                logger.info(f"[{datetime.now()}] Checking overdue rectifications...")
                RectificationService.check_and_notify_overdue()
                db.session.commit()
                logger.info(f"[{datetime.now()}] Overdue rectifications check completed")
        except Exception as e:
            logger.error(f"Error in _check_overdue_rectifications: {e}")
    
    @staticmethod
    def _check_budget_warnings():
        try:
            from app import create_app, db
            from app.services.budget_service import BudgetService
            
            app = create_app()
            with app.app_context():
                logger.info(f"[{datetime.now()}] Checking budget warnings...")
                BudgetService.check_budget_warnings()
                db.session.commit()
                logger.info(f"[{datetime.now()}] Budget warnings check completed")
        except Exception as e:
            logger.error(f"Error in _check_budget_warnings: {e}")
    
    @staticmethod
    def _send_reservation_reminders():
        try:
            from app import create_app, db
            from app.services.reservation_service import ReservationService
            
            app = create_app()
            with app.app_context():
                logger.info(f"[{datetime.now()}] Sending reservation reminders...")
                ReservationService.send_reservation_reminders()
                db.session.commit()
                logger.info(f"[{datetime.now()}] Reservation reminders sent")
        except Exception as e:
            logger.error(f"Error in _send_reservation_reminders: {e}")
    
    @staticmethod
    def _check_training_expiry():
        try:
            from app import create_app, db
            from app.models import User, UserSafetyTraining
            from app.services.notification_service import NotificationService
            from datetime import datetime, timedelta
            from sqlalchemy import and_
            
            app = create_app()
            with app.app_context():
                logger.info(f"[{datetime.now()}] Checking training expiry...")
                
                users = User.query.all()
                today = datetime.utcnow()
                warning_date = today + timedelta(days=7)
                
                for user in users:
                    latest_training = UserSafetyTraining.query.filter_by(
                        user_id=user.id,
                        is_completed=True
                    ).order_by(UserSafetyTraining.completed_at.desc()).first()
                    
                    if latest_training:
                        training_type = latest_training.training_type
                        if training_type and training_type.validity_days:
                            expiration_date = latest_training.completed_at + timedelta(days=training_type.validity_days)
                            
                            if today <= expiration_date <= warning_date:
                                existing_notification = Notification.query.filter(
                                    and_(
                                        Notification.user_id == user.id,
                                        Notification.notification_type == 'training_expiry',
                                        Notification.created_at > today - timedelta(days=1)
                                    )
                                ).first()
                                
                                if not existing_notification:
                                    NotificationService.notify_training_expiry(user)
                                    logger.info(f"Training expiry warning sent to user: {user.id}")
                
                db.session.commit()
                logger.info(f"[{datetime.now()}] Training expiry check completed")
        except Exception as e:
            logger.error(f"Error in _check_training_expiry: {e}")

scheduler_service = SchedulerService()

def init_scheduler(app):
    scheduler_service.init_app(app)
    return scheduler_service
