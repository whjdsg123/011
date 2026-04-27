from app import db
from app.models import (
    SafetyBudget, EquipmentPurchase, Laboratory, User, Hazard
)
from app.services.notification_service import NotificationService
from datetime import datetime
from sqlalchemy import and_

class BudgetService:
    
    @staticmethod
    def create_budget(laboratory_id, year, total_amount):
        lab = Laboratory.query.get(laboratory_id)
        if not lab:
            return None, '实验室不存在'
        
        existing_budget = SafetyBudget.query.filter_by(
            laboratory_id=laboratory_id,
            year=year
        ).first()
        
        if existing_budget:
            return None, f'该实验室{year}年预算已存在'
        
        budget = SafetyBudget(
            laboratory_id=laboratory_id,
            year=year,
            total_amount=total_amount,
            used_amount=0.0,
            frozen_amount=0.0
        )
        
        db.session.add(budget)
        db.session.commit()
        
        return budget, None
    
    @staticmethod
    def get_laboratory_budget(laboratory_id, year=None):
        query = SafetyBudget.query.filter_by(laboratory_id=laboratory_id)
        
        if year:
            query = query.filter_by(year=year)
            return query.first()
        
        return query.order_by(SafetyBudget.year.desc()).first()
    
    @staticmethod
    def get_budget_summary(laboratory_id, year=None):
        budget = BudgetService.get_laboratory_budget(laboratory_id, year)
        if not budget:
            return None, '预算不存在'
        
        summary = {
            'laboratory_id': budget.laboratory_id,
            'laboratory_name': budget.laboratory.name,
            'year': budget.year,
            'total_amount': budget.total_amount,
            'used_amount': budget.used_amount,
            'frozen_amount': budget.frozen_amount,
            'available_amount': budget.get_available_amount(),
            'usage_percentage': (budget.used_amount / budget.total_amount * 100) 
                               if budget.total_amount > 0 else 0
        }
        
        return summary, None
    
    @staticmethod
    def update_budget_amount(budget_id, new_total_amount):
        budget = SafetyBudget.query.get(budget_id)
        if not budget:
            return None, '预算不存在'
        
        used_and_frozen = budget.used_amount + budget.frozen_amount
        if new_total_amount < used_and_frozen:
            return None, '新的总金额不能小于已使用和冻结的金额之和'
        
        budget.total_amount = new_total_amount
        budget.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return budget, None
    
    @staticmethod
    def create_purchase_request(laboratory_id, requested_by_id, equipment_name,
                                 quantity, unit_price, purpose, supplier=None):
        lab = Laboratory.query.get(laboratory_id)
        if not lab:
            return None, '实验室不存在'
        
        requester = User.query.get(requested_by_id)
        if not requester:
            return None, '申请人不存在'
        
        if not lab.budget:
            return None, '实验室未设置预算'
        
        amount = quantity * unit_price
        
        if amount > lab.budget.get_available_amount():
            return None, f'预算不足。可用金额: {lab.budget.get_available_amount()}, 申请金额: {amount}'
        
        purchase = EquipmentPurchase(
            budget_id=lab.budget.id,
            requested_by_id=requested_by_id,
            equipment_name=equipment_name,
            quantity=quantity,
            unit_price=unit_price,
            amount=amount,
            purpose=purpose,
            supplier=supplier,
            status='pending'
        )
        
        db.session.add(purchase)
        db.session.commit()
        
        safety_managers = User.query.filter(
            User.role.in_(['safety_manager', 'admin'])
        ).all()
        
        for manager in safety_managers:
            NotificationService.create_notification(
                user_id=manager.id,
                notification_type='review_required',
                title='器材采购申请待审批',
                message=f"有新的器材采购申请待审批：\n"
                        f"申请人: {requester.real_name}\n"
                        f"器材名称: {equipment_name}\n"
                        f"数量: {quantity}\n"
                        f"金额: {amount}\n"
                        f"用途: {purpose}",
                related_type='purchase',
                related_id=purchase.id,
                priority='normal'
            )
        
        return purchase, None
    
    @staticmethod
    def approve_purchase(purchase_id, approver_id, approve, comments=None):
        purchase = EquipmentPurchase.query.get(purchase_id)
        if not purchase:
            return None, '采购申请不存在'
        
        if purchase.status != 'pending':
            return None, f'采购申请状态异常: {purchase.get_status_name()}'
        
        approver = User.query.get(approver_id)
        if not approver or not approver.has_permission('approve_purchase'):
            return None, '审批人无权限'
        
        if approve:
            lab = Laboratory.query.filter(
                Laboratory.members.any(id=purchase.requested_by_id)
            ).first()
            
            if not lab or not lab.budget:
                purchase.status = 'rejected'
                purchase.review_comments = '实验室预算未设置'
                db.session.commit()
                return None, '实验室预算未设置'
            
            if purchase.amount > lab.budget.get_available_amount():
                purchase.status = 'rejected'
                purchase.review_comments = '预算不足'
                db.session.commit()
                return None, '预算不足'
            
            purchase.status = 'approved'
            purchase.approved_by_id = approver_id
            purchase.approved_at = datetime.utcnow()
            purchase.review_comments = comments
            
            lab.budget.add_purchase(purchase)
            
            NotificationService.create_notification(
                user_id=purchase.requested_by_id,
                notification_type='system',
                title='采购申请已批准',
                message=f"您的器材采购申请「{purchase.equipment_name}」已批准。"
                        f"\n审批意见: {comments or '无'}",
                related_type='purchase',
                related_id=purchase.id,
                priority='normal'
            )
            
        else:
            purchase.status = 'rejected'
            purchase.approved_by_id = approver_id
            purchase.approved_at = datetime.utcnow()
            purchase.review_comments = comments
            
            NotificationService.create_notification(
                user_id=purchase.requested_by_id,
                notification_type='system',
                title='采购申请被拒绝',
                message=f"您的器材采购申请「{purchase.equipment_name}」被拒绝。"
                        f"\n拒绝原因: {comments or '无'}",
                related_type='purchase',
                related_id=purchase.id,
                priority='high'
            )
        
        db.session.commit()
        
        return purchase, None
    
    @staticmethod
    def update_purchase_status(purchase_id, new_status):
        purchase = EquipmentPurchase.query.get(purchase_id)
        if not purchase:
            return None, '采购申请不存在'
        
        valid_statuses = ['approved', 'purchased', 'delivered', 'rejected']
        if new_status not in valid_statuses:
            return None, f'无效的状态: {new_status}'
        
        purchase.status = new_status
        purchase.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return purchase, None
    
    @staticmethod
    def get_purchase_requests(laboratory_id=None, status=None, requested_by_id=None):
        query = EquipmentPurchase.query
        
        if laboratory_id:
            query = query.join(SafetyBudget).filter(
                SafetyBudget.laboratory_id == laboratory_id
            )
        
        if status:
            if isinstance(status, list):
                query = query.filter(EquipmentPurchase.status.in_(status))
            else:
                query = query.filter_by(status=status)
        
        if requested_by_id:
            query = query.filter_by(requested_by_id=requested_by_id)
        
        return query.order_by(EquipmentPurchase.created_at.desc()).all()
    
    @staticmethod
    def check_budget_warnings():
        budgets = SafetyBudget.query.all()
        
        for budget in budgets:
            available = budget.get_available_amount()
            total = budget.total_amount
            
            if total > 0:
                percentage = available / total * 100
                
                if percentage < 10:
                    lab = budget.laboratory
                    if lab and lab.manager_id:
                        existing_warning = NotificationService.query.filter(
                            and_(
                                NotificationService.user_id == lab.manager_id,
                                NotificationService.notification_type == 'budget_warning',
                                NotificationService.related_type == 'budget',
                                NotificationService.related_id == budget.id,
                                NotificationService.created_at > datetime.utcnow() - 
                                    __import__('datetime').timedelta(days=7)
                            )
                        ).first()
                        
                        if not existing_warning:
                            NotificationService.create_notification(
                                user_id=lab.manager_id,
                                notification_type='budget_warning',
                                title=f'预算预警: {lab.name}',
                                message=f"实验室 {lab.name} {budget.year}年预算即将用尽。"
                                        f"\n总预算: {total}"
                                        f"\n已使用: {budget.used_amount}"
                                        f"\n已冻结: {budget.frozen_amount}"
                                        f"\n可用余额: {available}"
                                        f"\n剩余比例: {percentage:.1f}%",
                                related_type='budget',
                                related_id=budget.id,
                                priority='high'
                            )
