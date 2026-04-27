from app import db, mail
from app.models import Notification, User, Hazard, Rectification, SafetyInspection, UserSafetyTraining
from flask_mail import Message
from flask import current_app, render_template
from datetime import datetime, timedelta

class NotificationService:
    
    @staticmethod
    def create_notification(user_id, notification_type, title, message, 
                            related_type=None, related_id=None, priority='normal'):
        notification = Notification(
            user_id=user_id,
            notification_type=notification_type,
            title=title,
            message=message,
            related_type=related_type,
            related_id=related_id,
            priority=priority
        )
        db.session.add(notification)
        db.session.commit()
        
        return notification
    
    @staticmethod
    def send_email(notification, user):
        try:
            msg = Message(
                subject=f"[实验室安全系统] {notification.title}",
                recipients=[user.email],
                body=notification.message
            )
            mail.send(msg)
            notification.mark_as_sent()
            db.session.commit()
            return True
        except Exception as e:
            print(f"发送邮件失败: {e}")
            return False
    
    @staticmethod
    def notify_training_expiry(user):
        title = '安全培训即将到期提醒'
        message = f"您好 {user.real_name}，您的安全培训即将或已经过期，请及时参加培训。"
        
        return NotificationService.create_notification(
            user_id=user.id,
            notification_type='training_expiry',
            title=title,
            message=message,
            priority='high'
        )
    
    @staticmethod
    def notify_rectification_overdue(rectification):
        user = rectification.assigned_to
        hazard = rectification.hazard
        
        title = '整改任务已逾期'
        message = f"您好 {user.real_name}，您负责的整改任务「{rectification.title}」已逾期。" \
                  f"请尽快完成整改并提交完成报告。"
        
        notification = NotificationService.create_notification(
            user_id=user.id,
            notification_type='rectification_overdue',
            title=title,
            message=message,
            related_type='rectification',
            related_id=rectification.id,
            priority='urgent'
        )
        
        if hazard.laboratory and hazard.laboratory.manager_id:
            NotificationService.create_notification(
                user_id=hazard.laboratory.manager_id,
                notification_type='rectification_overdue',
                title=f'整改逾期通知: {hazard.title}',
                message=f"实验室 {hazard.laboratory.name} 的隐患整改任务「{rectification.title}」已逾期。"
                        f"请关注整改进度。",
                related_type='rectification',
                related_id=rectification.id,
                priority='high'
            )
        
        return notification
    
    @staticmethod
    def notify_inspection_due(inspection):
        inspector = User.query.get(inspection.inspector_id)
        if not inspector:
            return None
        
        title = '安全检查待办提醒'
        message = f"您好 {inspector.real_name}，您有一个安全检查待办：" \
                  f"检查类型: {inspection.get_inspection_type_name()}" \
                  f"实验室: {inspection.laboratory.name}" \
                  f"检查日期: {inspection.inspection_date.strftime('%Y-%m-%d %H:%M')}"
        
        return NotificationService.create_notification(
            user_id=inspector.id,
            notification_type='inspection_due',
            title=title,
            message=message,
            related_type='inspection',
            related_id=inspection.id,
            priority='normal'
        )
    
    @staticmethod
    def notify_hazard_reported(hazard):
        if not hazard.laboratory:
            return None
        
        safety_managers = User.query.filter(
            User.role.in_(['safety_manager', 'admin'])
        ).all()
        
        title = '新隐患上报通知'
        message = f"实验室 {hazard.laboratory.name} 上报了新的安全隐患：" \
                  f"隐患标题: {hazard.title}" \
                  f"严重程度: {hazard.get_severity_name()}" \
                  f"请及时审核并安排整改。"
        
        notifications = []
        for manager in safety_managers:
            notification = NotificationService.create_notification(
                user_id=manager.id,
                notification_type='hazard_reported',
                title=title,
                message=message,
                related_type='hazard',
                related_id=hazard.id,
                priority='high' if hazard.severity_level in ['high', 'critical'] else 'normal'
            )
            notifications.append(notification)
        
        return notifications
    
    @staticmethod
    def notify_rectification_assigned(rectification):
        user = rectification.assigned_to
        if not user:
            return None
        
        hazard = rectification.hazard
        title = '整改任务分配通知'
        message = f"您好 {user.real_name}，您已被分配了一项整改任务：" \
                  f"隐患: {hazard.title}" \
                  f"整改内容: {rectification.title}" \
                  f"截止日期: {rectification.deadline.strftime('%Y-%m-%d') if rectification.deadline else '未设置'}" \
                  f"请按时完成整改。"
        
        return NotificationService.create_notification(
            user_id=user.id,
            notification_type='rectification_assigned',
            title=title,
            message=message,
            related_type='rectification',
            related_id=rectification.id,
            priority='normal'
        )
    
    @staticmethod
    def notify_review_required(submission):
        safety_managers = User.query.filter(
            User.role.in_(['safety_manager', 'admin'])
        ).all()
        
        title = '隐患提交待审核'
        message = f"有新的隐患提交待审核：" \
                  f"提交人: {submission.submitted_by.real_name}" \
                  f"隐患标题: {submission.title}" \
                  f"严重程度: {submission.severity_level}" \
                  f"请及时审核。"
        
        notifications = []
        for manager in safety_managers:
            notification = NotificationService.create_notification(
                user_id=manager.id,
                notification_type='review_required',
                title=title,
                message=message,
                related_type='submission',
                related_id=submission.id,
                priority='normal'
            )
            notifications.append(notification)
        
        return notifications
    
    @staticmethod
    def notify_reservation_confirmed(reservation):
        user = reservation.user
        
        title = '设备预约已确认'
        message = f"您好 {user.real_name}，您的设备预约已确认：" \
                  f"设备: {reservation.equipment.name}" \
                  f"预约时间: {reservation.start_time.strftime('%Y-%m-%d %H:%M')} - " \
                  f"{reservation.end_time.strftime('%Y-%m-%d %H:%M')}" \
                  f"请按时使用设备。"
        
        return NotificationService.create_notification(
            user_id=user.id,
            notification_type='reservation_confirmed',
            title=title,
            message=message,
            related_type='reservation',
            related_id=reservation.id,
            priority='normal'
        )
    
    @staticmethod
    def notify_reservation_reminder(reservation):
        user = reservation.user
        
        title = '设备预约提醒'
        message = f"您好 {user.real_name}，您预约的设备即将开始使用：" \
                  f"设备: {reservation.equipment.name}" \
                  f"预约时间: {reservation.start_time.strftime('%Y-%m-%d %H:%M')}" \
                  f"请按时到达并扫码开启设备。"
        
        return NotificationService.create_notification(
            user_id=user.id,
            notification_type='reservation_reminder',
            title=title,
            message=message,
            related_type='reservation',
            related_id=reservation.id,
            priority='normal'
        )
    
    @staticmethod
    def check_and_send_expiry_notifications():
        from sqlalchemy import and_
        
        today = datetime.utcnow()
        warning_date = today + timedelta(days=7)
        
        users_with_expiring_training = User.query.all()
        for user in users_with_expiring_training:
            if user.has_expired_training():
                existing_notification = Notification.query.filter(
                    and_(
                        Notification.user_id == user.id,
                        Notification.notification_type == 'training_expiry',
                        Notification.created_at > today - timedelta(days=1)
                    )
                ).first()
                
                if not existing_notification:
                    NotificationService.notify_training_expiry(user)
        
        overdue_rectifications = Rectification.query.filter(
            and_(
                Rectification.status.notin_(['completed', 'reviewed', 'pending_review']),
                Rectification.deadline < today
            )
        ).all()
        
        for rectification in overdue_rectifications:
            existing_notification = Notification.query.filter(
                and_(
                    Notification.related_type == 'rectification',
                    Notification.related_id == rectification.id,
                    Notification.notification_type == 'rectification_overdue',
                    Notification.created_at > today - timedelta(days=1)
                )
            ).first()
            
            if not existing_notification:
                NotificationService.notify_rectification_overdue(rectification)
        
        upcoming_inspections = SafetyInspection.query.filter(
            and_(
                SafetyInspection.status == 'scheduled',
                SafetyInspection.inspection_date >= today,
                SafetyInspection.inspection_date <= warning_date
            )
        ).all()
        
        for inspection in upcoming_inspections:
            existing_notification = Notification.query.filter(
                and_(
                    Notification.related_type == 'inspection',
                    Notification.related_id == inspection.id,
                    Notification.notification_type == 'inspection_due',
                    Notification.created_at > today - timedelta(days=1)
                )
            ).first()
            
            if not existing_notification:
                NotificationService.notify_inspection_due(inspection)
        
        db.session.commit()
