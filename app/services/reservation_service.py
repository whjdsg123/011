import uuid
from app import db
from app.models import (
    SafetyEquipment, EquipmentReservation, EquipmentUsageLog,
    Laboratory, User
)
from app.services.notification_service import NotificationService
from datetime import datetime, timedelta
from sqlalchemy import and_, or_

class ReservationService:
    
    @staticmethod
    def create_reservation(equipment_id, user_id, title, purpose, start_time, end_time):
        equipment = SafetyEquipment.query.get(equipment_id)
        if not equipment:
            return None, '设备不存在'
        
        user = User.query.get(user_id)
        if not user:
            return None, '用户不存在'
        
        if not equipment.can_user_reserve(user):
            return None, '您没有权限预约该设备'
        
        if equipment.status != 'available':
            return None, f'设备当前不可用: {equipment.get_status_name()}'
        
        duration_minutes = int((end_time - start_time).total_seconds() / 60)
        
        if duration_minutes < equipment.minimum_reservation_minutes:
            return None, f'预约时长不能少于 {equipment.minimum_reservation_minutes} 分钟'
        
        if equipment.maximum_reservation_minutes > 0 and \
           duration_minutes > equipment.maximum_reservation_minutes:
            return None, f'预约时长不能超过 {equipment.maximum_reservation_minutes} 分钟'
        
        if not equipment.is_available(start_time, end_time):
            return None, '该时间段设备已被预约或使用中'
        
        qr_code = str(uuid.uuid4())
        
        reservation = EquipmentReservation(
            equipment_id=equipment_id,
            user_id=user_id,
            title=title,
            purpose=purpose,
            start_time=start_time,
            end_time=end_time,
            status='confirmed',
            qr_code=qr_code
        )
        
        db.session.add(reservation)
        db.session.commit()
        
        NotificationService.notify_reservation_confirmed(reservation)
        
        return reservation, None
    
    @staticmethod
    def scan_qr_to_start(qr_code, user_id):
        reservation = EquipmentReservation.query.filter_by(qr_code=qr_code).first()
        
        if not reservation:
            return None, '预约记录不存在'
        
        if reservation.user_id != user_id:
            return None, '您不是该预约的预约人'
        
        now = datetime.utcnow()
        
        if now < reservation.start_time - timedelta(minutes=15):
            return None, '预约时间尚未到，提前15分钟内可以扫码开启'
        
        if now > reservation.end_time + timedelta(minutes=30):
            return None, '预约已过期'
        
        success = reservation.scan_qr_to_start()
        if not success:
            return None, '无法开启设备使用'
        
        db.session.commit()
        
        return reservation, None
    
    @staticmethod
    def scan_qr_to_end(qr_code, user_id):
        reservation = EquipmentReservation.query.filter_by(qr_code=qr_code).first()
        
        if not reservation:
            return None, '预约记录不存在'
        
        if reservation.user_id != user_id:
            return None, '您不是该预约的预约人'
        
        success = reservation.scan_qr_to_end()
        if not success:
            return None, '无法结束设备使用'
        
        db.session.commit()
        
        return reservation, None
    
    @staticmethod
    def cancel_reservation(reservation_id, user_id, reason=None):
        reservation = EquipmentReservation.query.get(reservation_id)
        
        if not reservation:
            return None, '预约记录不存在'
        
        if reservation.user_id != user_id:
            user = User.query.get(user_id)
            if not user or user.role not in ['admin', 'safety_manager']:
                return None, '您没有权限取消该预约'
        
        if reservation.status not in ['confirmed', 'pending']:
            return None, f'无法取消当前状态的预约: {reservation.get_status_name()}'
        
        reservation.status = 'cancelled'
        reservation.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return reservation, None
    
    @staticmethod
    def get_equipment_by_laboratory(laboratory_id, equipment_type=None, status=None):
        query = SafetyEquipment.query.filter_by(laboratory_id=laboratory_id)
        
        if equipment_type:
            query = query.filter_by(equipment_type=equipment_type)
        
        if status:
            query = query.filter_by(status=status)
        
        return query.order_by(SafetyEquipment.name).all()
    
    @staticmethod
    def get_equipment_availability(equipment_id, start_date, end_date):
        equipment = SafetyEquipment.query.get(equipment_id)
        if not equipment:
            return None, '设备不存在'
        
        reservations = EquipmentReservation.query.filter(
            and_(
                EquipmentReservation.equipment_id == equipment_id,
                EquipmentReservation.status.in_(['confirmed', 'in_use']),
                or_(
                    and_(
                        EquipmentReservation.start_time >= start_date,
                        EquipmentReservation.start_time <= end_date
                    ),
                    and_(
                        EquipmentReservation.end_time >= start_date,
                        EquipmentReservation.end_time <= end_date
                    ),
                    and_(
                        EquipmentReservation.start_time <= start_date,
                        EquipmentReservation.end_time >= end_date
                    )
                )
            )
        ).order_by(EquipmentReservation.start_time).all()
        
        unavailable_slots = []
        for res in reservations:
            unavailable_slots.append({
                'start_time': res.start_time,
                'end_time': res.end_time,
                'user_name': res.user.real_name if res.user else '未知用户'
            })
        
        return {
            'equipment': equipment,
            'unavailable_slots': unavailable_slots,
            'is_currently_available': equipment.status == 'available'
        }, None
    
    @staticmethod
    def get_user_reservations(user_id, status=None, future_only=True):
        query = EquipmentReservation.query.filter_by(user_id=user_id)
        
        if status:
            if isinstance(status, list):
                query = query.filter(EquipmentReservation.status.in_(status))
            else:
                query = query.filter_by(status=status)
        
        if future_only:
            query = query.filter(
                or_(
                    EquipmentReservation.status == 'in_use',
                    EquipmentReservation.end_time > datetime.utcnow()
                )
            )
        
        return query.order_by(EquipmentReservation.start_time.desc()).all()
    
    @staticmethod
    def get_usage_logs(equipment_id=None, user_id=None, start_date=None, end_date=None):
        query = EquipmentUsageLog.query
        
        if equipment_id:
            query = query.filter_by(equipment_id=equipment_id)
        
        if user_id:
            query = query.filter_by(user_id=user_id)
        
        if start_date:
            query = query.filter(EquipmentUsageLog.start_time >= start_date)
        
        if end_date:
            query = query.filter(EquipmentUsageLog.start_time <= end_date)
        
        return query.order_by(EquipmentUsageLog.start_time.desc()).all()
    
    @staticmethod
    def update_equipment_status(equipment_id, new_status, reason=None):
        equipment = SafetyEquipment.query.get(equipment_id)
        if not equipment:
            return None, '设备不存在'
        
        valid_statuses = ['available', 'maintenance', 'out_of_service']
        if new_status not in valid_statuses:
            return None, f'无效的设备状态: {new_status}'
        
        if new_status in ['maintenance', 'out_of_service']:
            active_reservations = EquipmentReservation.query.filter(
                and_(
                    EquipmentReservation.equipment_id == equipment_id,
                    EquipmentReservation.status.in_(['confirmed', 'in_use']),
                    EquipmentReservation.end_time > datetime.utcnow()
                )
            ).all()
            
            for reservation in active_reservations:
                reservation.status = 'cancelled'
                
                NotificationService.create_notification(
                    user_id=reservation.user_id,
                    notification_type='system',
                    title='设备预约被取消',
                    message=f"您预约的设备「{equipment.name}」因以下原因被取消："
                            f"{reason or '设备状态变更'}",
                    related_type='reservation',
                    related_id=reservation.id,
                    priority='high'
                )
        
        equipment.status = new_status
        equipment.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return equipment, None
    
    @staticmethod
    def send_reservation_reminders():
        now = datetime.utcnow()
        reminder_time = now + timedelta(hours=1)
        
        upcoming_reservations = EquipmentReservation.query.filter(
            and_(
                EquipmentReservation.status == 'confirmed',
                EquipmentReservation.start_time >= now,
                EquipmentReservation.start_time <= reminder_time
            )
        ).all()
        
        for reservation in upcoming_reservations:
            existing_reminder = NotificationService.query.filter(
                and_(
                    NotificationService.related_type == 'reservation',
                    NotificationService.related_id == reservation.id,
                    NotificationService.notification_type == 'reservation_reminder',
                    NotificationService.created_at > now - timedelta(hours=1)
                )
            ).first()
            
            if not existing_reminder:
                NotificationService.notify_reservation_reminder(reservation)
        
        db.session.commit()
