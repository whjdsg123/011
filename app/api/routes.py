from flask import jsonify, request, session
from flask_login import login_user, logout_user, login_required, current_user
from app.api import api
from app import db
from app.models import (
    User, Laboratory, Hazard, SafetyInspection, SafetyInspectionItem,
    SafetyInspectionResult, Rectification, RectificationReview,
    HazardSubmission, SafetyBudget, EquipmentPurchase,
    SafetyEquipment, EquipmentReservation, Notification
)
from app.services import (
    NotificationService, InspectionService, HazardService,
    RectificationService, BudgetService, ReservationService
)
from app.decorators import permission_required, safety_manager_required, safety_officer_required
from datetime import datetime, timedelta
from functools import wraps

def api_login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({
                'success': False,
                'message': '请先登录',
                'code': 401
            }), 401
        return f(*args, **kwargs)
    return decorated_function

def json_error_response(message, code=400):
    return jsonify({
        'success': False,
        'message': message,
        'code': code
    }), code

def json_success_response(data=None, message='操作成功'):
    response = {
        'success': True,
        'message': message,
        'code': 200
    }
    if data is not None:
        response['data'] = data
    return jsonify(response), 200

@api.route('/auth/login', methods=['POST'])
def api_login():
    data = request.get_json()
    
    if not data or 'username' not in data or 'password' not in data:
        return json_error_response('缺少必要参数')
    
    username = data.get('username')
    password = data.get('password')
    remember = data.get('remember_me', False)
    
    user = User.query.filter_by(username=username).first()
    if user is None:
        user = User.query.filter_by(email=username).first()
    
    if user is None or not user.check_password(password):
        return json_error_response('用户名或密码错误', 401)
    
    if not user.is_active:
        return json_error_response('账户已被禁用', 403)
    
    login_user(user, remember=remember)
    session.permanent = True
    
    user_data = {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'real_name': user.real_name,
        'role': user.role,
        'role_name': user.get_role_name(),
        'laboratory_id': user.laboratory_id
    }
    
    return json_success_response({
        'user': user_data,
        'has_expired_training': user.has_expired_training()
    }, '登录成功')

@api.route('/auth/logout', methods=['POST'])
@api_login_required
def api_logout():
    logout_user()
    return json_success_response(message='已退出登录')

@api.route('/auth/current-user', methods=['GET'])
@api_login_required
def api_current_user():
    user_data = {
        'id': current_user.id,
        'username': current_user.username,
        'email': current_user.email,
        'real_name': current_user.real_name,
        'phone': current_user.phone,
        'role': current_user.role,
        'role_name': current_user.get_role_name(),
        'laboratory_id': current_user.laboratory_id,
        'laboratory_name': current_user.laboratory.name if current_user.laboratory else None
    }
    
    return json_success_response({'user': user_data})

@api.route('/laboratories', methods=['GET'])
@api_login_required
def api_get_laboratories():
    laboratories = Laboratory.query.filter_by(is_active=True).all()
    
    labs_data = []
    for lab in laboratories:
        lab_data = {
            'id': lab.id,
            'name': lab.name,
            'code': lab.code,
            'category': lab.category,
            'category_name': lab.get_category_name(),
            'location': lab.location,
            'description': lab.description
        }
        labs_data.append(lab_data)
    
    return json_success_response({'laboratories': labs_data})

@api.route('/hazards', methods=['GET'])
@api_login_required
def api_get_hazards():
    status = request.args.get('status')
    laboratory_id = request.args.get('laboratory_id', type=int)
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    
    query = Hazard.query
    
    if current_user.role not in ['admin', 'safety_manager']:
        if current_user.laboratory_id:
            query = query.filter_by(laboratory_id=current_user.laboratory_id)
    elif laboratory_id:
        query = query.filter_by(laboratory_id=laboratory_id)
    
    if status:
        if ',' in status:
            status_list = status.split(',')
            query = query.filter(Hazard.status.in_(status_list))
        else:
            query = query.filter_by(status=status)
    
    pagination = query.order_by(Hazard.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    hazards_data = []
    for hazard in pagination.items:
        hazard_data = {
            'id': hazard.id,
            'title': hazard.title,
            'description': hazard.description,
            'category': hazard.category,
            'category_name': hazard.get_category_name(),
            'severity_level': hazard.severity_level,
            'severity_name': hazard.get_severity_name(),
            'status': hazard.status,
            'status_name': hazard.get_status_name(),
            'source': hazard.source,
            'source_name': hazard.get_source_name(),
            'estimated_cost': hazard.estimated_cost,
            'deadline': hazard.deadline.isoformat() if hazard.deadline else None,
            'is_overdue': hazard.is_overdue(),
            'laboratory_id': hazard.laboratory_id,
            'laboratory_name': hazard.laboratory.name if hazard.laboratory else None,
            'created_at': hazard.created_at.isoformat()
        }
        hazards_data.append(hazard_data)
    
    return json_success_response({
        'hazards': hazards_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    })

@api.route('/hazards/<int:hazard_id>', methods=['GET'])
@api_login_required
def api_get_hazard(hazard_id):
    hazard = Hazard.query.get_or_404(hazard_id)
    
    if current_user.role not in ['admin', 'safety_manager']:
        if hazard.laboratory_id != current_user.laboratory_id:
            return json_error_response('无权限访问', 403)
    
    rectifications_data = []
    for rect in hazard.rectifications:
        rect_data = {
            'id': rect.id,
            'title': rect.title,
            'description': rect.description,
            'status': rect.status,
            'status_name': rect.get_status_name(),
            'deadline': rect.deadline.isoformat() if rect.deadline else None,
            'is_overdue': rect.is_overdue(),
            'assigned_to_id': rect.assigned_to_id,
            'assigned_to_name': rect.assigned_to.real_name if rect.assigned_to else None,
            'actual_cost': rect.actual_cost,
            'progress_description': rect.progress_description,
            'is_active': rect.is_active,
            'created_at': rect.created_at.isoformat()
        }
        rectifications_data.append(rect_data)
    
    hazard_data = {
        'id': hazard.id,
        'title': hazard.title,
        'description': hazard.description,
        'category': hazard.category,
        'category_name': hazard.get_category_name(),
        'severity_level': hazard.severity_level,
        'severity_name': hazard.get_severity_name(),
        'status': hazard.status,
        'status_name': hazard.get_status_name(),
        'source': hazard.source,
        'source_name': hazard.get_source_name(),
        'estimated_cost': hazard.estimated_cost,
        'deadline': hazard.deadline.isoformat() if hazard.deadline else None,
        'is_overdue': hazard.is_overdue(),
        'laboratory_id': hazard.laboratory_id,
        'laboratory_name': hazard.laboratory.name if hazard.laboratory else None,
        'reported_by_id': hazard.reported_by_id,
        'reported_by_name': hazard.reported_by.real_name if hazard.reported_by else None,
        'created_at': hazard.created_at.isoformat(),
        'updated_at': hazard.updated_at.isoformat(),
        'rectifications': rectifications_data
    }
    
    return json_success_response({'hazard': hazard_data})

@api.route('/hazards/submit', methods=['POST'])
@safety_officer_required
@api_login_required
def api_submit_hazard():
    data = request.get_json()
    
    required_fields = ['laboratory_id', 'title', 'description', 'category', 'severity_level']
    for field in required_fields:
        if field not in data:
            return json_error_response(f'缺少必要参数: {field}')
    
    laboratory_id = data.get('laboratory_id')
    title = data.get('title')
    description = data.get('description')
    category = data.get('category')
    severity_level = data.get('severity_level')
    estimated_cost = data.get('estimated_cost', 0.0)
    photos = data.get('photos', [])
    
    submission, similar_hazards = HazardService.submit_hazard_by_officer(
        laboratory_id=laboratory_id,
        title=title,
        description=description,
        category=category,
        severity_level=severity_level,
        submitted_by_id=current_user.id,
        estimated_cost=estimated_cost,
        photos=photos
    )
    
    if submission is None:
        return json_error_response(similar_hazards)
    
    similar_data = []
    if similar_hazards:
        for hazard in similar_hazards:
            similar_data.append({
                'id': hazard.id,
                'title': hazard.title,
                'severity_level': hazard.severity_level,
                'status': hazard.status
            })
    
    return json_success_response({
        'submission_id': submission.id,
        'status': submission.status,
        'duplicate_status': submission.duplicate_check_status,
        'similar_hazards': similar_data
    }, '隐患已提交，等待审核')

@api.route('/submissions/<int:submission_id>/review', methods=['POST'])
@safety_manager_required
@api_login_required
def api_review_submission(submission_id):
    data = request.get_json()
    
    if 'approve' not in data:
        return json_error_response('缺少必要参数: approve')
    
    approve = data.get('approve')
    comments = data.get('comments')
    
    submission, error = HazardService.review_submission(
        submission_id=submission_id,
        reviewer_id=current_user.id,
        approve=approve,
        comments=comments
    )
    
    if submission is None:
        return json_error_response(error)
    
    return json_success_response({
        'submission_id': submission.id,
        'status': submission.status,
        'hazard_id': submission.hazard.id if submission.hazard else None
    }, f"隐患提交已{'通过' if approve else '拒绝'}")

@api.route('/rectifications/<int:rectification_id>/complete', methods=['POST'])
@api_login_required
def api_complete_rectification(rectification_id):
    data = request.get_json()
    
    rectification = Rectification.query.get_or_404(rectification_id)
    
    if rectification.assigned_to_id != current_user.id:
        if current_user.role not in ['admin', 'safety_manager']:
            return json_error_response('无权限操作此整改任务', 403)
    
    if 'description' not in data:
        return json_error_response('缺少必要参数: description')
    
    description = data.get('description')
    actual_cost = data.get('actual_cost', 0.0)
    photos = data.get('photos', [])
    
    result, error = RectificationService.submit_rectification_completion(
        rectification_id=rectification_id,
        user_id=current_user.id,
        description=description,
        actual_cost=actual_cost,
        photos=photos
    )
    
    if result is None:
        return json_error_response(error)
    
    return json_success_response({
        'rectification_id': result.id,
        'status': result.status
    }, '整改完成已提交，等待复查')

@api.route('/rectifications/<int:rectification_id>/review', methods=['POST'])
@safety_manager_required
@api_login_required
def api_review_rectification(rectification_id):
    data = request.get_json()
    
    if 'status' not in data:
        return json_error_response('缺少必要参数: status')
    
    status = data.get('status')
    comments = data.get('comments')
    photo_url = data.get('photo_url')
    
    if status not in ['approved', 'rejected', 'needs_further_work']:
        return json_error_response('无效的复查状态')
    
    result, error = RectificationService.review_rectification(
        rectification_id=rectification_id,
        reviewer_id=current_user.id,
        status=status,
        comments=comments,
        photo_url=photo_url
    )
    
    if result is None:
        return json_error_response(error)
    
    return json_success_response({
        'review_id': result.id,
        'status': result.status
    }, f"复查已完成: {result.get_status_name()}")

@api.route('/inspections', methods=['GET'])
@api_login_required
def api_get_inspections():
    status = request.args.get('status')
    laboratory_id = request.args.get('laboratory_id', type=int)
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    
    query = SafetyInspection.query
    
    if current_user.role not in ['admin', 'safety_manager']:
        query = query.filter(
            (SafetyInspection.inspector_id == current_user.id) |
            (SafetyInspection.laboratory_id == current_user.laboratory_id)
        )
    elif laboratory_id:
        query = query.filter_by(laboratory_id=laboratory_id)
    
    if status:
        query = query.filter_by(status=status)
    
    pagination = query.order_by(SafetyInspection.inspection_date.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    inspections_data = []
    for inspection in pagination.items:
        inspection_data = {
            'id': inspection.id,
            'laboratory_id': inspection.laboratory_id,
            'laboratory_name': inspection.laboratory.name if inspection.laboratory else None,
            'inspection_type': inspection.inspection_type,
            'inspection_type_name': inspection.get_inspection_type_name(),
            'inspection_date': inspection.inspection_date.isoformat() if inspection.inspection_date else None,
            'inspector_id': inspection.inspector_id,
            'inspector_name': User.query.get(inspection.inspector_id).real_name if User.query.get(inspection.inspector_id) else None,
            'status': inspection.status,
            'status_name': inspection.get_status_name(),
            'hazards_count': inspection.get_hazards_count(),
            'notes': inspection.notes,
            'created_at': inspection.created_at.isoformat()
        }
        inspections_data.append(inspection_data)
    
    return json_success_response({
        'inspections': inspections_data,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    })

@api.route('/inspection-items', methods=['GET'])
@api_login_required
def api_get_inspection_items():
    items_by_category = InspectionService.get_inspection_items_by_category()
    
    result = {}
    for category_key, category_data in items_by_category.items():
        items_data = []
        for item in category_data['items']:
            item_data = {
                'id': item.id,
                'title': item.title,
                'description': item.description,
                'standard': item.standard
            }
            items_data.append(item_data)
        
        result[category_key] = {
            'name': category_data['name'],
            'items': items_data
        }
    
    return json_success_response({'inspection_items': result})

@api.route('/equipment', methods=['GET'])
@api_login_required
def api_get_equipment():
    laboratory_id = request.args.get('laboratory_id', type=int)
    equipment_type = request.args.get('type')
    status = request.args.get('status')
    
    query = SafetyEquipment.query
    
    if current_user.role not in ['admin', 'safety_manager']:
        if current_user.laboratory_id:
            query = query.filter_by(laboratory_id=current_user.laboratory_id)
    elif laboratory_id:
        query = query.filter_by(laboratory_id=laboratory_id)
    
    if equipment_type:
        query = query.filter_by(equipment_type=equipment_type)
    
    if status:
        query = query.filter_by(status=status)
    
    equipment_list = query.order_by(SafetyEquipment.name).all()
    
    equipment_data = []
    for eq in equipment_list:
        eq_data = {
            'id': eq.id,
            'name': eq.name,
            'code': eq.code,
            'equipment_type': eq.equipment_type,
            'equipment_type_name': eq.get_type_name(),
            'laboratory_id': eq.laboratory_id,
            'laboratory_name': eq.laboratory.name if eq.laboratory else None,
            'location': eq.location,
            'description': eq.description,
            'status': eq.status,
            'status_name': eq.get_status_name(),
            'requires_permission': eq.requires_permission,
            'minimum_reservation_minutes': eq.minimum_reservation_minutes,
            'maximum_reservation_minutes': eq.maximum_reservation_minutes,
            'can_reserve': eq.can_user_reserve(current_user)
        }
        equipment_data.append(eq_data)
    
    return json_success_response({'equipment': equipment_data})

@api.route('/equipment/<int:equipment_id>/availability', methods=['GET'])
@api_login_required
def api_get_equipment_availability(equipment_id):
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')
    
    if not start_date_str or not end_date_str:
        today = datetime.utcnow().date()
        start_date = datetime.combine(today, datetime.min.time())
        end_date = start_date + timedelta(days=7)
    else:
        try:
            start_date = datetime.fromisoformat(start_date_str)
            end_date = datetime.fromisoformat(end_date_str)
        except ValueError:
            return json_error_response('无效的日期格式')
    
    result, error = ReservationService.get_equipment_availability(
        equipment_id=equipment_id,
        start_date=start_date,
        end_date=end_date
    )
    
    if result is None:
        return json_error_response(error)
    
    unavailable_slots_data = []
    for slot in result['unavailable_slots']:
        slot_data = {
            'start_time': slot['start_time'].isoformat(),
            'end_time': slot['end_time'].isoformat(),
            'user_name': slot['user_name']
        }
        unavailable_slots_data.append(slot_data)
    
    return json_success_response({
        'equipment_id': result['equipment'].id,
        'equipment_name': result['equipment'].name,
        'is_currently_available': result['is_currently_available'],
        'unavailable_slots': unavailable_slots_data
    })

@api.route('/reservations', methods=['POST'])
@api_login_required
def api_create_reservation():
    data = request.get_json()
    
    required_fields = ['equipment_id', 'title', 'start_time', 'end_time']
    for field in required_fields:
        if field not in data:
            return json_error_response(f'缺少必要参数: {field}')
    
    try:
        start_time = datetime.fromisoformat(data.get('start_time'))
        end_time = datetime.fromisoformat(data.get('end_time'))
    except ValueError:
        return json_error_response('无效的日期时间格式')
    
    equipment_id = data.get('equipment_id')
    title = data.get('title')
    purpose = data.get('purpose', '')
    
    reservation, error = ReservationService.create_reservation(
        equipment_id=equipment_id,
        user_id=current_user.id,
        title=title,
        purpose=purpose,
        start_time=start_time,
        end_time=end_time
    )
    
    if reservation is None:
        return json_error_response(error)
    
    return json_success_response({
        'reservation_id': reservation.id,
        'status': reservation.status,
        'qr_code': reservation.qr_code,
        'start_time': reservation.start_time.isoformat(),
        'end_time': reservation.end_time.isoformat()
    }, '预约成功')

@api.route('/reservations/scan-start', methods=['POST'])
@api_login_required
def api_scan_start():
    data = request.get_json()
    
    if 'qr_code' not in data:
        return json_error_response('缺少必要参数: qr_code')
    
    qr_code = data.get('qr_code')
    
    reservation, error = ReservationService.scan_qr_to_start(
        qr_code=qr_code,
        user_id=current_user.id
    )
    
    if reservation is None:
        return json_error_response(error)
    
    return json_success_response({
        'reservation_id': reservation.id,
        'status': reservation.status,
        'actual_start_time': reservation.actual_start_time.isoformat()
    }, '设备已开启')

@api.route('/reservations/scan-end', methods=['POST'])
@api_login_required
def api_scan_end():
    data = request.get_json()
    
    if 'qr_code' not in data:
        return json_error_response('缺少必要参数: qr_code')
    
    qr_code = data.get('qr_code')
    
    reservation, error = ReservationService.scan_qr_to_end(
        qr_code=qr_code,
        user_id=current_user.id
    )
    
    if reservation is None:
        return json_error_response(error)
    
    return json_success_response({
        'reservation_id': reservation.id,
        'status': reservation.status,
        'actual_end_time': reservation.actual_end_time.isoformat(),
        'usage_minutes': reservation.usage_minutes
    }, '设备使用已结束')

@api.route('/reservations/<int:reservation_id>/cancel', methods=['POST'])
@api_login_required
def api_cancel_reservation(reservation_id):
    data = request.get_json() or {}
    reason = data.get('reason')
    
    reservation, error = ReservationService.cancel_reservation(
        reservation_id=reservation_id,
        user_id=current_user.id,
        reason=reason
    )
    
    if reservation is None:
        return json_error_response(error)
    
    return json_success_response({
        'reservation_id': reservation.id,
        'status': reservation.status
    }, '预约已取消')

@api.route('/my-reservations', methods=['GET'])
@api_login_required
def api_get_my_reservations():
    status = request.args.get('status')
    future_only = request.args.get('future_only', 'true').lower() == 'true'
    
    reservations = ReservationService.get_user_reservations(
        user_id=current_user.id,
        status=status,
        future_only=future_only
    )
    
    reservations_data = []
    for res in reservations:
        res_data = {
            'id': res.id,
            'equipment_id': res.equipment_id,
            'equipment_name': res.equipment.name if res.equipment else None,
            'title': res.title,
            'purpose': res.purpose,
            'start_time': res.start_time.isoformat(),
            'end_time': res.end_time.isoformat(),
            'actual_start_time': res.actual_start_time.isoformat() if res.actual_start_time else None,
            'actual_end_time': res.actual_end_time.isoformat() if res.actual_end_time else None,
            'usage_minutes': res.usage_minutes,
            'status': res.status,
            'status_name': res.get_status_name(),
            'qr_code': res.qr_code
        }
        reservations_data.append(res_data)
    
    return json_success_response({'reservations': reservations_data})

@api.route('/budgets/<int:laboratory_id>', methods=['GET'])
@safety_manager_required
@api_login_required
def api_get_budget(laboratory_id):
    year = request.args.get('year', type=int)
    
    summary, error = BudgetService.get_budget_summary(
        laboratory_id=laboratory_id,
        year=year
    )
    
    if summary is None:
        return json_error_response(error)
    
    return json_success_response({'budget': summary})

@api.route('/purchases', methods=['POST'])
@api_login_required
def api_create_purchase():
    data = request.get_json()
    
    required_fields = ['equipment_name', 'quantity', 'unit_price', 'purpose']
    for field in required_fields:
        if field not in data:
            return json_error_response(f'缺少必要参数: {field}')
    
    if not current_user.laboratory_id:
        return json_error_response('您没有所属实验室')
    
    equipment_name = data.get('equipment_name')
    quantity = data.get('quantity')
    unit_price = data.get('unit_price')
    purpose = data.get('purpose')
    supplier = data.get('supplier')
    
    purchase, error = BudgetService.create_purchase_request(
        laboratory_id=current_user.laboratory_id,
        requested_by_id=current_user.id,
        equipment_name=equipment_name,
        quantity=quantity,
        unit_price=unit_price,
        purpose=purpose,
        supplier=supplier
    )
    
    if purchase is None:
        return json_error_response(error)
    
    return json_success_response({
        'purchase_id': purchase.id,
        'status': purchase.status,
        'amount': purchase.amount
    }, '采购申请已提交')

@api.route('/purchases/<int:purchase_id>/approve', methods=['POST'])
@safety_manager_required
@api_login_required
def api_approve_purchase(purchase_id):
    data = request.get_json()
    
    if 'approve' not in data:
        return json_error_response('缺少必要参数: approve')
    
    approve = data.get('approve')
    comments = data.get('comments')
    
    purchase, error = BudgetService.approve_purchase(
        purchase_id=purchase_id,
        approver_id=current_user.id,
        approve=approve,
        comments=comments
    )
    
    if purchase is None:
        return json_error_response(error)
    
    return json_success_response({
        'purchase_id': purchase.id,
        'status': purchase.status
    }, f"采购申请已{'批准' if approve else '拒绝'}")

@api.route('/notifications', methods=['GET'])
@api_login_required
def api_get_notifications():
    is_read = request.args.get('is_read')
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    
    query = Notification.query.filter_by(user_id=current_user.id)
    
    if is_read is not None:
        query = query.filter_by(is_read=is_read.lower() == 'true')
    
    pagination = query.order_by(Notification.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    notifications_data = []
    for notification in pagination.items:
        notification_data = {
            'id': notification.id,
            'notification_type': notification.notification_type,
            'notification_type_name': notification.get_type_name(),
            'title': notification.title,
            'message': notification.message,
            'related_type': notification.related_type,
            'related_id': notification.related_id,
            'priority': notification.priority,
            'priority_name': notification.get_priority_name(),
            'is_read': notification.is_read,
            'read_at': notification.read_at.isoformat() if notification.read_at else None,
            'created_at': notification.created_at.isoformat()
        }
        notifications_data.append(notification_data)
    
    unread_count = Notification.query.filter_by(
        user_id=current_user.id,
        is_read=False
    ).count()
    
    return json_success_response({
        'notifications': notifications_data,
        'unread_count': unread_count,
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    })

@api.route('/notifications/<int:notification_id>/read', methods=['POST'])
@api_login_required
def api_mark_notification_read(notification_id):
    notification = Notification.query.get_or_404(notification_id)
    
    if notification.user_id != current_user.id and current_user.role != 'admin':
        return json_error_response('无权限操作', 403)
    
    notification.mark_as_read()
    db.session.commit()
    
    return json_success_response(message='通知已标记为已读')

@api.route('/notifications/read-all', methods=['POST'])
@api_login_required
def api_mark_all_notifications_read():
    notifications = Notification.query.filter_by(
        user_id=current_user.id,
        is_read=False
    ).all()
    
    for notification in notifications:
        notification.mark_as_read()
    
    db.session.commit()
    
    return json_success_response({
        'marked_count': len(notifications)
    }, '所有通知已标记为已读')

@api.route('/dashboard/stats', methods=['GET'])
@api_login_required
def api_get_dashboard_stats():
    lab = current_user.laboratory
    
    stats = {
        'total_hazards': 0,
        'active_hazards': 0,
        'overdue_hazards': 0,
        'pending_reviews': 0,
        'upcoming_inspections': 0,
        'my_tasks': 0,
        'unread_notifications': 0
    }
    
    from sqlalchemy import and_
    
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
    
    stats['unread_notifications'] = Notification.query.filter_by(
        user_id=current_user.id,
        is_read=False
    ).count()
    
    return json_success_response({'stats': stats})

@api.route('/tasks/check-expiry', methods=['POST'])
@api_login_required
def api_check_expiry():
    if current_user.role not in ['admin', 'safety_manager']:
        return json_error_response('无权限执行此操作', 403)
    
    NotificationService.check_and_send_expiry_notifications()
    RectificationService.check_and_notify_overdue()
    BudgetService.check_budget_warnings()
    ReservationService.send_reservation_reminders()
    
    return json_success_response(message='过期检查和通知发送完成')

@api.route('/scheduler/status', methods=['GET'])
@api_login_required
def api_get_scheduler_status():
    if current_user.role not in ['admin', 'safety_manager']:
        return json_error_response('无权限执行此操作', 403)
    
    from app.services.scheduler_service import scheduler_service
    
    jobs = scheduler_service.get_jobs()
    
    return json_success_response({
        'is_running': scheduler_service.is_running(),
        'jobs': jobs,
        'job_count': len(jobs)
    })

@api.route('/scheduler/jobs', methods=['GET'])
@api_login_required
def api_get_scheduler_jobs():
    if current_user.role not in ['admin', 'safety_manager']:
        return json_error_response('无权限执行此操作', 403)
    
    from app.services.scheduler_service import scheduler_service
    
    jobs = scheduler_service.get_jobs()
    
    return json_success_response({
        'jobs': jobs,
        'count': len(jobs)
    })

@api.route('/scheduler/jobs/<job_id>/run', methods=['POST'])
@api_login_required
def api_run_job_manually(job_id):
    if current_user.role not in ['admin', 'safety_manager']:
        return json_error_response('无权限执行此操作', 403)
    
    from app.services.scheduler_service import scheduler_service
    
    success = scheduler_service.run_job_now(job_id)
    
    if success:
        return json_success_response(message=f'任务 {job_id} 已手动执行')
    else:
        return json_error_response(f'任务 {job_id} 执行失败或不存在')

@api.route('/scheduler/start', methods=['POST'])
@api_login_required
def api_start_scheduler():
    if current_user.role != 'admin':
        return json_error_response('无权限执行此操作', 403)
    
    from app.services.scheduler_service import scheduler_service
    
    scheduler_service.start()
    
    return json_success_response({
        'is_running': scheduler_service.is_running()
    }, '调度器已启动')

@api.route('/scheduler/stop', methods=['POST'])
@api_login_required
def api_stop_scheduler():
    if current_user.role != 'admin':
        return json_error_response('无权限执行此操作', 403)
    
    from app.services.scheduler_service import scheduler_service
    
    scheduler_service.stop()
    
    return json_success_response({
        'is_running': scheduler_service.is_running()
    }, '调度器已停止')

@api.route('/scheduler/jobs/<job_id>/remove', methods=['POST'])
@api_login_required
def api_remove_job(job_id):
    if current_user.role != 'admin':
        return json_error_response('无权限执行此操作', 403)
    
    from app.services.scheduler_service import scheduler_service
    
    success = scheduler_service.remove_job(job_id)
    
    if success:
        return json_success_response(message=f'任务 {job_id} 已移除')
    else:
        return json_error_response(f'任务 {job_id} 不存在或移除失败')
