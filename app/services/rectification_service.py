from app import db
from app.models import (
    Rectification, RectificationReview, RectificationPhoto,
    Hazard, User, SafetyBudget, Laboratory
)
from app.services.notification_service import NotificationService
from datetime import datetime
from sqlalchemy import and_

class RectificationService:
    
    @staticmethod
    def create_rectification(hazard_id, assigned_to_id, title, description, deadline):
        hazard = Hazard.query.get(hazard_id)
        if not hazard:
            return None, '隐患不存在'
        
        assignee = User.query.get(assigned_to_id)
        if not assignee:
            return None, '被分配人不存在'
        
        for rect in hazard.rectifications:
            if rect.is_active:
                rect.is_active = False
        
        rectification = Rectification(
            hazard_id=hazard_id,
            assigned_to_id=assigned_to_id,
            title=title,
            description=description,
            deadline=deadline,
            status='assigned',
            is_active=True
        )
        
        db.session.add(rectification)
        
        hazard.status = 'rectification_in_progress'
        hazard.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        NotificationService.notify_rectification_assigned(rectification)
        
        return rectification, None
    
    @staticmethod
    def start_rectification(rectification_id, user_id):
        rectification = Rectification.query.get(rectification_id)
        if not rectification:
            return None, '整改记录不存在'
        
        if rectification.assigned_to_id != user_id:
            return None, '您不是该整改任务的负责人'
        
        if rectification.status not in ['assigned', 'delayed']:
            return None, f'整改状态异常: {rectification.get_status_name()}'
        
        rectification.status = 'in_progress'
        rectification.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return rectification, None
    
    @staticmethod
    def submit_rectification_completion(rectification_id, user_id, description, 
                                         actual_cost=0.0, photos=None):
        rectification = Rectification.query.get(rectification_id)
        if not rectification:
            return None, '整改记录不存在'
        
        if rectification.assigned_to_id != user_id:
            return None, '您不是该整改任务的负责人'
        
        if rectification.status not in ['in_progress', 'assigned', 'delayed']:
            return None, f'整改状态异常: {rectification.get_status_name()}'
        
        success = rectification.submit_completion(description, actual_cost)
        if not success:
            return None, '提交完成失败'
        
        if photos:
            for photo_url in photos:
                photo = RectificationPhoto(
                    rectification_id=rectification.id,
                    photo_url=photo_url,
                    photo_type='after',
                    uploaded_by_id=user_id
                )
                db.session.add(photo)
        
        db.session.commit()
        
        safety_managers = User.query.filter(
            User.role.in_(['safety_manager', 'admin'])
        ).all()
        
        for manager in safety_managers:
            NotificationService.create_notification(
                user_id=manager.id,
                notification_type='review_required',
                title='整改完成待复查',
                message=f"整改任务「{rectification.title}」已完成，等待复查。\n"
                        f"隐患: {rectification.hazard.title}\n"
                        f"整改人: {rectification.assigned_to.real_name}",
                related_type='rectification',
                related_id=rectification.id,
                priority='normal'
            )
        
        return rectification, None
    
    @staticmethod
    def review_rectification(rectification_id, reviewer_id, status, comments=None, 
                            photo_url=None):
        rectification = Rectification.query.get(rectification_id)
        if not rectification:
            return None, '整改记录不存在'
        
        if rectification.status != 'pending_review':
            return None, f'整改状态异常: {rectification.get_status_name()}'
        
        reviewer = User.query.get(reviewer_id)
        if not reviewer or reviewer.role not in ['safety_manager', 'admin']:
            return None, '复查人无权限'
        
        review = RectificationReview(
            rectification_id=rectification_id,
            reviewer_id=reviewer_id,
            status=status,
            comments=comments,
            photo_url=photo_url
        )
        
        db.session.add(review)
        
        if status == 'approved':
            rectification.status = 'reviewed'
            rectification.hazard.status = 'closed'
            
            hazard = rectification.hazard
            lab = hazard.laboratory
            if lab and lab.budget and hazard.estimated_cost > 0:
                actual_cost = rectification.actual_cost
                if actual_cost > 0:
                    lab.budget.use_frozen_budget(actual_cost)
                else:
                    lab.budget.unfreeze_budget(hazard.estimated_cost)
            
            NotificationService.create_notification(
                user_id=rectification.assigned_to_id,
                notification_type='system',
                title='整改复查通过',
                message=f"您负责的整改任务「{rectification.title}」已通过复查，隐患已关闭。",
                related_type='rectification',
                related_id=rectification.id,
                priority='normal'
            )
            
        elif status == 'needs_further_work':
            rectification.status = 'in_progress'
            rectification.hazard.status = 'rectification_in_progress'
            
            NotificationService.create_notification(
                user_id=rectification.assigned_to_id,
                notification_type='system',
                title='整改需进一步完善',
                message=f"您负责的整改任务「{rectification.title}」复查不通过，"
                        f"需要进一步整改。\n复查意见: {comments or '无'}",
                related_type='rectification',
                related_id=rectification.id,
                priority='high'
            )
            
        elif status == 'rejected':
            rectification.status = 'in_progress'
            rectification.hazard.status = 'rectification_in_progress'
            
            NotificationService.create_notification(
                user_id=rectification.assigned_to_id,
                notification_type='system',
                title='整改复查被驳回',
                message=f"您负责的整改任务「{rectification.title}」复查被驳回。"
                        f"\n复查意见: {comments or '无'}",
                related_type='rectification',
                related_id=rectification.id,
                priority='urgent'
            )
        
        db.session.commit()
        
        return review, None
    
    @staticmethod
    def add_rectification_photo(rectification_id, photo_url, description, 
                                 photo_type='during', uploaded_by_id=None):
        rectification = Rectification.query.get(rectification_id)
        if not rectification:
            return None, '整改记录不存在'
        
        photo = RectificationPhoto(
            rectification_id=rectification_id,
            photo_url=photo_url,
            description=description,
            photo_type=photo_type,
            uploaded_by_id=uploaded_by_id
        )
        
        db.session.add(photo)
        db.session.commit()
        
        return photo, None
    
    @staticmethod
    def get_overdue_rectifications(laboratory_id=None):
        today = datetime.utcnow()
        query = Rectification.query.filter(
            and_(
                Rectification.status.notin_(['completed', 'reviewed', 'pending_review']),
                Rectification.deadline < today,
                Rectification.is_active == True
            )
        )
        
        if laboratory_id:
            query = query.join(Hazard).filter(Hazard.laboratory_id == laboratory_id)
        
        return query.order_by(Rectification.deadline).all()
    
    @staticmethod
    def get_user_rectifications(user_id, status=None):
        query = Rectification.query.filter_by(
            assigned_to_id=user_id,
            is_active=True
        )
        
        if status:
            if isinstance(status, list):
                query = query.filter(Rectification.status.in_(status))
            else:
                query = query.filter_by(status=status)
        
        return query.order_by(Rectification.created_at.desc()).all()
    
    @staticmethod
    def get_pending_reviews(laboratory_id=None):
        query = Rectification.query.filter_by(
            status='pending_review',
            is_active=True
        )
        
        if laboratory_id:
            query = query.join(Hazard).filter(Hazard.laboratory_id == laboratory_id)
        
        return query.order_by(Rectification.updated_at.desc()).all()
    
    @staticmethod
    def check_and_notify_overdue():
        overdue_rectifications = RectificationService.get_overdue_rectifications()
        
        for rectification in overdue_rectifications:
            if rectification.status != 'delayed':
                rectification.status = 'delayed'
            
            NotificationService.notify_rectification_overdue(rectification)
        
        db.session.commit()
