from app import db
from app.models import (
    Hazard, HazardSubmission, Laboratory, User, Rectification,
    HazardPhoto, SubmissionPhoto, SafetyBudget
)
from app.services.notification_service import NotificationService
from app.services.duplicate_detection_service import DuplicateDetectionService
from datetime import datetime, timedelta
from sqlalchemy import and_, or_

class HazardService:
    
    @staticmethod
    def create_hazard(laboratory_id, title, description, category, severity_level,
                      source='inspection', estimated_cost=0.0, deadline=None,
                      reported_by_id=None, inspection_result_id=None):
        lab = Laboratory.query.get(laboratory_id)
        if not lab:
            return None, '实验室不存在'
        
        hazard = Hazard(
            laboratory_id=laboratory_id,
            inspection_result_id=inspection_result_id,
            title=title,
            description=description,
            category=category,
            severity_level=severity_level,
            source=source,
            status='reported',
            estimated_cost=estimated_cost,
            deadline=deadline,
            reported_by_id=reported_by_id
        )
        
        if estimated_cost > 0 and lab.budget:
            if not lab.budget.freeze_budget(estimated_cost):
                return None, '预算不足，无法冻结整改经费'
        
        db.session.add(hazard)
        db.session.commit()
        
        NotificationService.notify_hazard_reported(hazard)
        
        return hazard, None
    
    @staticmethod
    def submit_hazard_by_officer(laboratory_id, title, description, category,
                                  severity_level, submitted_by_id, estimated_cost=0.0,
                                  photos=None):
        lab = Laboratory.query.get(laboratory_id)
        if not lab:
            return None, '实验室不存在'
        
        submitter = User.query.get(submitted_by_id)
        if not submitter:
            return None, '提交人不存在'
        
        submission = HazardSubmission(
            laboratory_id=laboratory_id,
            title=title,
            description=description,
            category=category,
            severity_level=severity_level,
            estimated_cost=estimated_cost,
            submitted_by_id=submitted_by_id,
            status='pending_review'
        )
        
        db.session.add(submission)
        db.session.flush()
        
        if photos:
            for photo_url in photos:
                photo = SubmissionPhoto(
                    submission_id=submission.id,
                    photo_url=photo_url,
                    uploaded_by_id=submitted_by_id
                )
                db.session.add(photo)
        
        duplicate_result = DuplicateDetectionService.update_submission_duplicate_status(submission)
        
        similar_hazards = []
        for match in duplicate_result.matches:
            hazard_detail = DuplicateDetectionService.get_hazard_details_for_match(match.hazard_id)
            if hazard_detail:
                hazard_detail['match_confidence'] = match.confidence
                hazard_detail['match_reason'] = match.match_reason
                similar_hazards.append(hazard_detail)
        
        db.session.commit()
        
        NotificationService.notify_review_required(submission)
        
        return submission, {
            'is_duplicate': duplicate_result.is_duplicate,
            'confidence': duplicate_result.confidence,
            'matches': similar_hazards,
            'details': duplicate_result.details
        }
    
    @staticmethod
    def review_submission(submission_id, reviewer_id, approve, comments=None):
        submission = HazardSubmission.query.get(submission_id)
        if not submission:
            return None, '提交记录不存在'
        
        if submission.status != 'pending_review':
            return None, f'提交状态异常: {submission.get_status_name()}'
        
        reviewer = User.query.get(reviewer_id)
        if not reviewer or reviewer.role not in ['safety_manager', 'admin']:
            return None, '审核人无权限'
        
        if approve:
            if submission.duplicate_check_status in ['possible_duplicate', 'definite_duplicate']:
                return None, '存在相似隐患，请先确认是否重复'
            
            success = submission.approve(reviewer)
            if not success:
                db.session.rollback()
                return None, '审核通过失败'
            
            if submission.hazard:
                NotificationService.notify_hazard_reported(submission.hazard)
        else:
            submission.status = 'rejected'
            submission.approved_by_id = reviewer_id
            submission.approved_at = datetime.utcnow()
            submission.review_comments = comments
            
            lab = Laboratory.query.get(submission.laboratory_id)
            if lab and lab.budget and submission.estimated_cost > 0:
                lab.budget.unfreeze_budget(submission.estimated_cost)
        
        db.session.commit()
        
        return submission, None
    
    @staticmethod
    def get_hazards_by_status(status, laboratory_id=None):
        query = Hazard.query
        
        if status:
            if isinstance(status, list):
                query = query.filter(Hazard.status.in_(status))
            else:
                query = query.filter_by(status=status)
        
        if laboratory_id:
            query = query.filter_by(laboratory_id=laboratory_id)
        
        return query.order_by(Hazard.created_at.desc()).all()
    
    @staticmethod
    def get_overdue_hazards(laboratory_id=None):
        today = datetime.utcnow()
        query = Hazard.query.filter(
            and_(
                Hazard.status.notin_(['closed', 'rejected', 'rectification_completed']),
                Hazard.deadline < today
            )
        )
        
        if laboratory_id:
            query = query.filter_by(laboratory_id=laboratory_id)
        
        return query.order_by(Hazard.deadline).all()
    
    @staticmethod
    def assign_rectification(hazard_id, assigned_to_id, title, description, deadline,
                             estimated_cost=None):
        hazard = Hazard.query.get(hazard_id)
        if not hazard:
            return None, '隐患不存在'
        
        if hazard.status not in ['reported', 'confirmed', 'pending_review']:
            return None, f'隐患状态异常: {hazard.get_status_name()}'
        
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
        
        if estimated_cost is not None and hazard.laboratory and hazard.laboratory.budget:
            if hazard.estimated_cost > 0:
                hazard.laboratory.budget.unfreeze_budget(hazard.estimated_cost)
            
            hazard.estimated_cost = estimated_cost
            if estimated_cost > 0:
                if not hazard.laboratory.budget.freeze_budget(estimated_cost):
                    db.session.rollback()
                    return None, '预算不足'
        
        db.session.commit()
        
        NotificationService.notify_rectification_assigned(rectification)
        
        return rectification, None
    
    @staticmethod
    def update_hazard_status(hazard_id, new_status, updated_by_id=None):
        hazard = Hazard.query.get(hazard_id)
        if not hazard:
            return None, '隐患不存在'
        
        valid_transitions = {
            'reported': ['confirmed', 'pending_review', 'rejected'],
            'confirmed': ['rectification_in_progress', 'pending_review'],
            'rectification_in_progress': ['rectification_completed', 'pending_review'],
            'rectification_completed': ['pending_review', 'closed'],
            'pending_review': ['closed', 'rectification_in_progress', 'confirmed'],
            'rejected': [],
            'closed': []
        }
        
        current_status = hazard.status
        if new_status not in valid_transitions.get(current_status, []):
            return None, f'无法从 {hazard.get_status_name()} 转换到新状态'
        
        hazard.status = new_status
        hazard.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return hazard, None
    
    @staticmethod
    def get_hazard_statistics(laboratory_id=None, start_date=None, end_date=None):
        query = Hazard.query
        
        if laboratory_id:
            query = query.filter_by(laboratory_id=laboratory_id)
        
        if start_date:
            query = query.filter(Hazard.created_at >= start_date)
        
        if end_date:
            query = query.filter(Hazard.created_at <= end_date)
        
        hazards = query.all()
        
        stats = {
            'total': len(hazards),
            'by_status': {},
            'by_severity': {},
            'by_category': {},
            'overdue': 0,
            'closed': 0
        }
        
        for hazard in hazards:
            status_name = hazard.get_status_name()
            stats['by_status'][status_name] = stats['by_status'].get(status_name, 0) + 1
            
            severity_name = hazard.get_severity_name()
            stats['by_severity'][severity_name] = stats['by_severity'].get(severity_name, 0) + 1
            
            category_name = hazard.get_category_name()
            stats['by_category'][category_name] = stats['by_category'].get(category_name, 0) + 1
            
            if hazard.is_overdue():
                stats['overdue'] += 1
            
            if hazard.status == 'closed':
                stats['closed'] += 1
        
        stats['closure_rate'] = (stats['closed'] / stats['total'] * 100) if stats['total'] > 0 else 0
        
        return stats
    
    @staticmethod
    def add_hazard_photo(hazard_id, photo_url, description, photo_type='before', uploaded_by_id=None):
        hazard = Hazard.query.get(hazard_id)
        if not hazard:
            return None, '隐患不存在'
        
        photo = HazardPhoto(
            hazard_id=hazard_id,
            photo_url=photo_url,
            description=description,
            photo_type=photo_type,
            uploaded_by_id=uploaded_by_id
        )
        
        db.session.add(photo)
        db.session.commit()
        
        return photo, None
