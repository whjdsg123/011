from flask import render_template, flash, redirect, url_for, request
from flask_login import login_required, current_user
from app.main import main
from app.models import (
    User, Laboratory, Hazard, SafetyInspection, Rectification,
    SafetyEquipment, EquipmentReservation, Notification, SafetyBudget
)
from sqlalchemy import func, and_
from datetime import datetime, timedelta

@main.route('/')
@main.route('/index')
@login_required
def index():
    lab = current_user.laboratory
    
    stats = {
        'total_hazards': 0,
        'active_hazards': 0,
        'overdue_hazards': 0,
        'pending_reviews': 0,
        'upcoming_inspections': 0,
        'my_tasks': 0
    }
    
    if current_user.role in ['admin', 'safety_manager']:
        stats['total_hazards'] = Hazard.query.count()
        stats['active_hazards'] = Hazard.query.filter(
            Hazard.status.notin_(['closed', 'rejected'])
        ).count()
        stats['overdue_hazards'] = Hazard.query.filter(
            and_(
                Hazard.status.notin_(['closed', 'rejected']),
                Hazard.deadline < datetime.utcnow()
            )
        ).count()
        stats['pending_reviews'] = Rectification.query.filter_by(
            status='pending_review'
        ).count()
    else:
        if lab:
            stats['total_hazards'] = Hazard.query.filter_by(
                laboratory_id=lab.id
            ).count()
            stats['active_hazards'] = Hazard.query.filter(
                and_(
                    Hazard.laboratory_id == lab.id,
                    Hazard.status.notin_(['closed', 'rejected'])
                )
            ).count()
    
    stats['my_tasks'] = Rectification.query.filter_by(
        assigned_to_id=current_user.id,
        is_active=True
    ).count()
    
    today = datetime.utcnow().date()
    next_week = today + timedelta(days=7)
    
    stats['upcoming_inspections'] = SafetyInspection.query.filter(
        and_(
            SafetyInspection.inspection_date >= today,
            SafetyInspection.inspection_date <= next_week,
            SafetyInspection.status == 'scheduled'
        )
    ).count()
    
    unread_notifications = Notification.query.filter_by(
        user_id=current_user.id,
        is_read=False
    ).order_by(Notification.created_at.desc()).limit(5).all()
    
    recent_hazards = []
    if current_user.role in ['admin', 'safety_manager']:
        recent_hazards = Hazard.query.order_by(
            Hazard.created_at.desc()
        ).limit(10).all()
    elif lab:
        recent_hazards = Hazard.query.filter_by(
            laboratory_id=lab.id
        ).order_by(Hazard.created_at.desc()).limit(10).all()
    
    return render_template(
        'main/index.html',
        stats=stats,
        unread_notifications=unread_notifications,
        recent_hazards=recent_hazards,
        lab=lab
    )

@main.route('/dashboard')
@login_required
def dashboard():
    return redirect(url_for('main.index'))

@main.route('/notifications')
@login_required
def notifications():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    notifications_query = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc())
    
    pagination = notifications_query.paginate(
        page=page, 
        per_page=per_page, 
        error_out=False
    )
    
    return render_template(
        'main/notifications.html',
        pagination=pagination,
        notifications=pagination.items
    )

@main.route('/notifications/<int:id>/read')
@login_required
def mark_notification_read(id):
    notification = Notification.query.get_or_404(id)
    
    if notification.user_id != current_user.id and current_user.role != 'admin':
        flash('您没有权限执行此操作。', 'danger')
        return redirect(url_for('main.notifications'))
    
    notification.mark_as_read()
    from app import db
    db.session.commit()
    
    return redirect(request.referrer or url_for('main.notifications'))

@main.route('/notifications/read-all')
@login_required
def mark_all_notifications_read():
    notifications = Notification.query.filter_by(
        user_id=current_user.id,
        is_read=False
    ).all()
    
    for notification in notifications:
        notification.mark_as_read()
    
    from app import db
    db.session.commit()
    
    flash('所有通知已标记为已读。', 'success')
    return redirect(url_for('main.notifications'))
