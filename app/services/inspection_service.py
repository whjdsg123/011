from app import db
from app.models import (
    SafetyInspection, SafetyInspectionItem, SafetyInspectionResult,
    Laboratory, User, Hazard
)
from app.services.notification_service import NotificationService
from datetime import datetime, timedelta
from sqlalchemy import and_

class InspectionService:
    
    @staticmethod
    def create_inspection(laboratory_id, inspection_type, inspection_date, 
                         inspector_id, notes=None):
        lab = Laboratory.query.get(laboratory_id)
        if not lab:
            return None, '实验室不存在'
        
        inspector = User.query.get(inspector_id)
        if not inspector:
            return None, '检查人员不存在'
        
        inspection = SafetyInspection(
            laboratory_id=laboratory_id,
            inspection_type=inspection_type,
            inspection_date=inspection_date,
            inspector_id=inspector_id,
            status='scheduled',
            notes=notes
        )
        
        db.session.add(inspection)
        db.session.commit()
        
        return inspection, None
    
    @staticmethod
    def get_inspection_items_by_category():
        categories = SafetyInspectionItem.CATEGORIES
        result = {}
        
        for category_key, category_name in categories.items():
            items = SafetyInspectionItem.query.filter_by(
                category=category_key,
                is_active=True
            ).all()
            result[category_key] = {
                'name': category_name,
                'items': items
            }
        
        return result
    
    @staticmethod
    def start_inspection(inspection_id):
        inspection = SafetyInspection.query.get(inspection_id)
        if not inspection:
            return None, '检查记录不存在'
        
        if inspection.status != 'scheduled':
            return None, f'检查状态异常: {inspection.get_status_name()}'
        
        inspection.status = 'in_progress'
        db.session.commit()
        
        return inspection, None
    
    @staticmethod
    def add_inspection_result(inspection_id, item_id, inspector_id, 
                             hazard_found, status, severity_level=None,
                             description=None, recommendation=None, photo_url=None):
        inspection = SafetyInspection.query.get(inspection_id)
        if not inspection:
            return None, '检查记录不存在'
        
        item = SafetyInspectionItem.query.get(item_id)
        if not item:
            return None, '检查项目不存在'
        
        result = SafetyInspectionResult(
            inspection_id=inspection_id,
            item_id=item_id,
            inspector_id=inspector_id,
            inspection_date=datetime.utcnow(),
            hazard_found=hazard_found,
            status=status,
            severity_level=severity_level,
            description=description,
            recommendation=recommendation,
            photo_url=photo_url
        )
        
        db.session.add(result)
        db.session.commit()
        
        if hazard_found and description:
            hazard = result.create_hazard()
            if hazard:
                db.session.commit()
                NotificationService.notify_hazard_reported(hazard)
        
        return result, None
    
    @staticmethod
    def complete_inspection(inspection_id, notes=None):
        inspection = SafetyInspection.query.get(inspection_id)
        if not inspection:
            return None, '检查记录不存在'
        
        if inspection.status != 'in_progress':
            return None, f'检查状态异常: {inspection.get_status_name()}'
        
        inspection.status = 'completed'
        if notes:
            inspection.notes = notes
        inspection.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return inspection, None
    
    @staticmethod
    def cancel_inspection(inspection_id, reason=None):
        inspection = SafetyInspection.query.get(inspection_id)
        if not inspection:
            return None, '检查记录不存在'
        
        if inspection.status not in ['scheduled', 'in_progress']:
            return None, f'检查状态异常: {inspection.get_status_name()}'
        
        inspection.status = 'cancelled'
        if reason:
            inspection.notes = f"取消原因: {reason}"
        inspection.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return inspection, None
    
    @staticmethod
    def get_upcoming_inspections(days=7):
        today = datetime.utcnow().date()
        end_date = today + timedelta(days=days)
        
        return SafetyInspection.query.filter(
            and_(
                SafetyInspection.inspection_date >= today,
                SafetyInspection.inspection_date <= end_date,
                SafetyInspection.status == 'scheduled'
            )
        ).order_by(SafetyInspection.inspection_date).all()
    
    @staticmethod
    def create_monthly_inspections(laboratory_id, inspector_id, year, month):
        lab = Laboratory.query.get(laboratory_id)
        if not lab:
            return None, '实验室不存在'
        
        inspections = []
        for week in range(1, 5):
            inspection_date = datetime(year, month, 1 + (week-1)*7, 9, 0)
            
            inspection = SafetyInspection(
                laboratory_id=laboratory_id,
                inspection_type='weekly',
                inspection_date=inspection_date,
                inspector_id=inspector_id,
                status='scheduled'
            )
            inspections.append(inspection)
            db.session.add(inspection)
        
        db.session.commit()
        
        return inspections, None
    
    @staticmethod
    def get_inspection_statistics(laboratory_id=None, start_date=None, end_date=None):
        query = SafetyInspection.query
        
        if laboratory_id:
            query = query.filter_by(laboratory_id=laboratory_id)
        
        if start_date:
            query = query.filter(SafetyInspection.inspection_date >= start_date)
        
        if end_date:
            query = query.filter(SafetyInspection.inspection_date <= end_date)
        
        inspections = query.all()
        
        stats = {
            'total': len(inspections),
            'by_status': {},
            'by_type': {},
            'hazards_found': 0
        }
        
        for inspection in inspections:
            status_name = inspection.get_status_name()
            stats['by_status'][status_name] = stats['by_status'].get(status_name, 0) + 1
            
            type_name = inspection.get_inspection_type_name()
            stats['by_type'][type_name] = stats['by_type'].get(type_name, 0) + 1
            
            stats['hazards_found'] += inspection.get_hazards_count()
        
        return stats
