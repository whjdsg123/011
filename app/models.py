from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from app import db

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    real_name = db.Column(db.String(64))
    phone = db.Column(db.String(20))
    role = db.Column(db.String(20), default='staff')
    laboratory_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    
    laboratory = db.relationship('Laboratory', backref='members')
    submissions = db.relationship('HazardSubmission', backref='submitted_by', lazy='dynamic')
    approvals = db.relationship('HazardSubmission', backref='approved_by', lazy='dynamic')
    reservations = db.relationship('EquipmentReservation', backref='user', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic')
    safety_trainings = db.relationship('UserSafetyTraining', backref='user', lazy='dynamic')
    inspection_results = db.relationship('SafetyInspectionResult', backref='inspector', lazy='dynamic')
    
    ROLES = {
        'admin': '系统管理员',
        'safety_officer': '安全员',
        'safety_manager': '安全主管',
        'staff': '普通员工'
    }
    
    PERMISSIONS = {
        'admin': ['administer_system', 'manage_users', 'view_all'],
        'safety_officer': ['submit_hazard', 'conduct_inspection', 'manage_reservation'],
        'safety_manager': ['review_hazard', 'manage_budget', 'approve_purchase', 'view_all'],
        'staff': ['view_lab_hazards', 'make_reservation', 'view_own_notifications']
    }
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def has_permission(self, permission):
        if self.role == 'admin':
            return True
        return permission in self.PERMISSIONS.get(self.role, [])
    
    def get_role_name(self):
        return self.ROLES.get(self.role, '未知角色')
    
    def has_expired_training(self):
        from sqlalchemy import func
        latest_training = UserSafetyTraining.query.filter_by(
            user_id=self.id,
            is_completed=True
        ).order_by(UserSafetyTraining.completed_at.desc()).first()
        
        if not latest_training:
            return True
        
        training_type = SafetyTrainingType.query.get(latest_training.training_type_id)
        if not training_type or not training_type.validity_days:
            return False
        
        expiration_date = latest_training.completed_at + timedelta(days=training_type.validity_days)
        return datetime.utcnow() > expiration_date

class Laboratory(db.Model):
    __tablename__ = 'laboratories'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    location = db.Column(db.String(200))
    description = db.Column(db.Text)
    manager_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    
    CATEGORIES = {
        'chemistry': '化学实验室',
        'biology': '生物实验室',
        'physics': '物理实验室',
        'electronics': '电子实验室',
        'mechanical': '机械实验室',
        'medical': '医学实验室',
        'environmental': '环境实验室'
    }
    
    budget = db.relationship('SafetyBudget', backref='laboratory', uselist=False)
    hazards = db.relationship('Hazard', backref='laboratory', lazy='dynamic')
    inspections = db.relationship('SafetyInspection', backref='laboratory', lazy='dynamic')
    equipment = db.relationship('SafetyEquipment', backref='laboratory', lazy='dynamic')
    
    def get_category_name(self):
        return self.CATEGORIES.get(self.category, '未知类别')
    
    def get_frozen_budget(self):
        if self.budget:
            return self.budget.get_frozen_amount()
        return 0.0
    
    def get_available_budget(self):
        if self.budget:
            return self.budget.get_available_amount()
        return 0.0

class SafetyBudget(db.Model):
    __tablename__ = 'safety_budgets'
    
    id = db.Column(db.Integer, primary_key=True)
    laboratory_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), unique=True, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    total_amount = db.Column(db.Float, default=0.0)
    used_amount = db.Column(db.Float, default=0.0)
    frozen_amount = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    purchases = db.relationship('EquipmentPurchase', backref='budget', lazy='dynamic')
    
    def get_available_amount(self):
        return self.total_amount - self.used_amount - self.frozen_amount
    
    def freeze_budget(self, amount):
        available = self.get_available_amount()
        if amount <= available:
            self.frozen_amount += amount
            return True
        return False
    
    def unfreeze_budget(self, amount):
        if amount <= self.frozen_amount:
            self.frozen_amount -= amount
            return True
        return False
    
    def use_frozen_budget(self, amount):
        if amount <= self.frozen_amount:
            self.frozen_amount -= amount
            self.used_amount += amount
            return True
        return False
    
    def add_purchase(self, purchase):
        if purchase.amount <= self.get_available_amount():
            self.used_amount += purchase.amount
            purchase.budget_id = self.id
            return True
        return False

class SafetyInspection(db.Model):
    __tablename__ = 'safety_inspections'
    
    id = db.Column(db.Integer, primary_key=True)
    laboratory_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), nullable=False)
    inspection_date = db.Column(db.DateTime, nullable=False)
    inspector_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    inspection_type = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(20), default='scheduled')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    INSPECTION_TYPES = {
        'daily': '日常检查',
        'weekly': '周检',
        'monthly': '月检',
        'quarterly': '季度检查',
        'special': '专项检查',
        'emergency': '紧急检查'
    }
    
    STATUS = {
        'scheduled': '已安排',
        'in_progress': '进行中',
        'completed': '已完成',
        'cancelled': '已取消'
    }
    
    results = db.relationship('SafetyInspectionResult', backref='inspection', lazy='dynamic')
    
    def get_inspection_type_name(self):
        return self.INSPECTION_TYPES.get(self.inspection_type, '未知类型')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def get_hazards_count(self):
        count = 0
        for result in self.results:
            if result.hazard_found:
                count += 1
        return count

class SafetyInspectionItem(db.Model):
    __tablename__ = 'safety_inspection_items'
    
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    standard = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    CATEGORIES = {
        'fire_safety': '消防安全',
        'chemical_safety': '化学品安全',
        'equipment_safety': '设备安全',
        'electrical_safety': '电气安全',
        'personal_protection': '个人防护',
        'waste_disposal': '废弃物处理',
        'emergency_equipment': '应急设备'
    }
    
    results = db.relationship('SafetyInspectionResult', backref='item', lazy='dynamic')
    
    def get_category_name(self):
        return self.CATEGORIES.get(self.category, '未知类别')

class SafetyInspectionResult(db.Model):
    __tablename__ = 'safety_inspection_results'
    
    id = db.Column(db.Integer, primary_key=True)
    inspection_id = db.Column(db.Integer, db.ForeignKey('safety_inspections.id'), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey('safety_inspection_items.id'), nullable=False)
    inspector_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    inspection_date = db.Column(db.DateTime, default=datetime.utcnow)
    hazard_found = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(20), default='compliant')
    severity_level = db.Column(db.String(20))
    description = db.Column(db.Text)
    recommendation = db.Column(db.Text)
    photo_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    STATUS = {
        'compliant': '合规',
        'non_compliant': '不合规',
        'needs_attention': '需关注',
        'critical': '严重'
    }
    
    SEVERITY_LEVELS = {
        'low': '低',
        'medium': '中',
        'high': '高',
        'critical': '严重'
    }
    
    hazard = db.relationship('Hazard', backref='inspection_result', uselist=False)
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def get_severity_name(self):
        return self.SEVERITY_LEVELS.get(self.severity_level, '未设置')
    
    def create_hazard(self):
        if self.hazard_found and not self.hazard:
            hazard = Hazard(
                laboratory_id=self.inspection.laboratory_id,
                inspection_result_id=self.id,
                title=f"检查发现隐患: {self.item.title}",
                description=self.description,
                severity_level=self.severity_level,
                source='inspection',
                status='reported'
            )
            db.session.add(hazard)
            return hazard
        return None

class Hazard(db.Model):
    __tablename__ = 'hazards'
    
    id = db.Column(db.Integer, primary_key=True)
    laboratory_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), nullable=False)
    inspection_result_id = db.Column(db.Integer, db.ForeignKey('safety_inspection_results.id'))
    submission_id = db.Column(db.Integer, db.ForeignKey('hazard_submissions.id'))
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    severity_level = db.Column(db.String(20), default='medium')
    source = db.Column(db.String(20), default='inspection')
    status = db.Column(db.String(20), default='reported')
    estimated_cost = db.Column(db.Float, default=0.0)
    deadline = db.Column(db.DateTime)
    reported_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    reported_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    CATEGORIES = {
        'fire_safety': '消防安全',
        'chemical_safety': '化学品安全',
        'equipment_safety': '设备安全',
        'electrical_safety': '电气安全',
        'personal_protection': '个人防护',
        'waste_disposal': '废弃物处理',
        'emergency_equipment': '应急设备',
        'other': '其他'
    }
    
    SEVERITY_LEVELS = {
        'low': '低',
        'medium': '中',
        'high': '高',
        'critical': '严重'
    }
    
    STATUS = {
        'reported': '已上报',
        'pending_review': '待审核',
        'confirmed': '已确认',
        'rectification_in_progress': '整改中',
        'rectification_completed': '整改完成',
        'pending_review': '待复查',
        'closed': '已关闭',
        'rejected': '已驳回'
    }
    
    SOURCE = {
        'inspection': '检查发现',
        'submission': '安全员上报',
        'employee_report': '员工举报'
    }
    
    rectifications = db.relationship('Rectification', backref='hazard', lazy='dynamic')
    photos = db.relationship('HazardPhoto', backref='hazard', lazy='dynamic')
    reported_by = db.relationship('User', backref='reported_hazards')
    
    def get_category_name(self):
        return self.CATEGORIES.get(self.category, '未知类别')
    
    def get_severity_name(self):
        return self.SEVERITY_LEVELS.get(self.severity_level, '未知级别')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def get_source_name(self):
        return self.SOURCE.get(self.source, '未知来源')
    
    def is_overdue(self):
        if self.deadline and self.status not in ['closed', 'rectification_completed']:
            return datetime.utcnow() > self.deadline
        return False
    
    def get_active_rectification(self):
        return self.rectifications.filter_by(is_active=True).first()

class HazardSubmission(db.Model):
    __tablename__ = 'hazard_submissions'
    
    id = db.Column(db.Integer, primary_key=True)
    laboratory_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    severity_level = db.Column(db.String(20), default='medium')
    estimated_cost = db.Column(db.Float, default=0.0)
    submitted_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='pending_review')
    duplicate_check_status = db.Column(db.String(20), default='pending')
    duplicate_check_result = db.Column(db.Text)
    approved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    approved_at = db.Column(db.DateTime)
    review_comments = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    STATUS = {
        'pending_review': '待审核',
        'under_review': '审核中',
        'duplicate_found': '发现重复',
        'approved': '已通过',
        'rejected': '已驳回'
    }
    
    DUPLICATE_STATUS = {
        'pending': '待检查',
        'checking': '检查中',
        'no_duplicate': '无重复',
        'possible_duplicate': '可能重复',
        'definite_duplicate': '确定重复'
    }
    
    hazard = db.relationship('Hazard', backref='submission', uselist=False)
    photos = db.relationship('SubmissionPhoto', backref='submission', lazy='dynamic')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def get_duplicate_status_name(self):
        return self.DUPLICATE_STATUS.get(self.duplicate_check_status, '未知')
    
    def check_for_duplicates(self):
        similar_hazards = Hazard.query.filter(
            Hazard.laboratory_id == self.laboratory_id,
            Hazard.status.notin_(['closed', 'rejected']),
            Hazard.title.like(f'%{self.title}%')
        ).all()
        
        if similar_hazards:
            self.duplicate_check_status = 'possible_duplicate'
            self.duplicate_check_result = f"发现 {len(similar_hazards)} 个相似隐患"
            return similar_hazards
        
        self.duplicate_check_status = 'no_duplicate'
        return []
    
    def approve(self, user):
        if self.status != 'pending_review':
            return False
        
        if self.duplicate_check_status in ['possible_duplicate', 'definite_duplicate']:
            return False
        
        self.status = 'approved'
        self.approved_by_id = user.id
        self.approved_at = datetime.utcnow()
        
        hazard = Hazard(
            laboratory_id=self.laboratory_id,
            submission_id=self.id,
            title=self.title,
            description=self.description,
            category=self.category,
            severity_level=self.severity_level,
            estimated_cost=self.estimated_cost,
            source='submission',
            status='confirmed',
            reported_by_id=self.submitted_by_id
        )
        
        if hazard.estimated_cost > 0:
            lab = Laboratory.query.get(self.laboratory_id)
            if lab.budget:
                lab.budget.freeze_budget(hazard.estimated_cost)
        
        db.session.add(hazard)
        return True

class Rectification(db.Model):
    __tablename__ = 'rectifications'
    
    id = db.Column(db.Integer, primary_key=True)
    hazard_id = db.Column(db.Integer, db.ForeignKey('hazards.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    assigned_to_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    deadline = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='assigned')
    actual_cost = db.Column(db.Float, default=0.0)
    progress_description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = db.Column(db.DateTime)
    
    STATUS = {
        'assigned': '已分配',
        'in_progress': '进行中',
        'delayed': '已延期',
        'completed': '已完成',
        'pending_review': '待复查',
        'reviewed': '已复查'
    }
    
    assigned_to = db.relationship('User', backref='assigned_rectifications')
    reviews = db.relationship('RectificationReview', backref='rectification', lazy='dynamic')
    photos = db.relationship('RectificationPhoto', backref='rectification', lazy='dynamic')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def is_overdue(self):
        if self.deadline and self.status not in ['completed', 'reviewed', 'pending_review']:
            return datetime.utcnow() > self.deadline
        return False
    
    def submit_completion(self, description, cost=0.0):
        if self.status not in ['in_progress', 'assigned']:
            return False
        
        self.status = 'pending_review'
        self.progress_description = description
        self.actual_cost = cost
        self.completed_at = datetime.utcnow()
        
        self.hazard.status = 'pending_review'
        return True

class RectificationReview(db.Model):
    __tablename__ = 'rectification_reviews'
    
    id = db.Column(db.Integer, primary_key=True)
    rectification_id = db.Column(db.Integer, db.ForeignKey('rectifications.id'), nullable=False)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    review_date = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), nullable=False)
    comments = db.Column(db.Text)
    photo_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    STATUS = {
        'approved': '通过',
        'rejected': '驳回',
        'needs_further_work': '需进一步整改'
    }
    
    reviewer = db.relationship('User', backref='reviews')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def close_hazard(self):
        if self.status == 'approved':
            self.rectification.status = 'reviewed'
            self.rectification.hazard.status = 'closed'
            
            hazard = self.rectification.hazard
            if hazard.estimated_cost > 0:
                lab = hazard.laboratory
                if lab.budget:
                    actual_cost = self.rectification.actual_cost
                    if actual_cost > 0:
                        lab.budget.use_frozen_budget(actual_cost)
                    else:
                        lab.budget.unfreeze_budget(hazard.estimated_cost)
            
            return True
        return False

class SafetyEquipment(db.Model):
    __tablename__ = 'safety_equipment'
    
    id = db.Column(db.Integer, primary_key=True)
    laboratory_id = db.Column(db.Integer, db.ForeignKey('laboratories.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    equipment_type = db.Column(db.String(50), nullable=False)
    location = db.Column(db.String(100))
    description = db.Column(db.Text)
    qr_code = db.Column(db.String(100), unique=True)
    status = db.Column(db.String(20), default='available')
    minimum_reservation_minutes = db.Column(db.Integer, default=15)
    maximum_reservation_minutes = db.Column(db.Integer, default=120)
    requires_permission = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    EQUIPMENT_TYPES = {
        'eyewash': '洗眼器',
        'fume_hood': '通风橱',
        'safety_shower': '安全淋浴',
        'fire_extinguisher': '灭火器',
        'first_aid_kit': '急救箱',
        'gas_mask': '防毒面具',
        'chemical_storage': '化学品储存柜',
        'other': '其他'
    }
    
    STATUS = {
        'available': '可用',
        'in_use': '使用中',
        'reserved': '已预约',
        'maintenance': '维护中',
        'out_of_service': '停用'
    }
    
    reservations = db.relationship('EquipmentReservation', backref='equipment', lazy='dynamic')
    usage_logs = db.relationship('EquipmentUsageLog', backref='equipment', lazy='dynamic')
    
    def get_type_name(self):
        return self.EQUIPMENT_TYPES.get(self.equipment_type, '未知类型')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def is_available(self, start_time, end_time):
        if self.status != 'available':
            return False
        
        overlapping = EquipmentReservation.query.filter(
            EquipmentReservation.equipment_id == self.id,
            EquipmentReservation.status.in_(['confirmed', 'in_use']),
            EquipmentReservation.start_time < end_time,
            EquipmentReservation.end_time > start_time
        ).first()
        
        return overlapping is None
    
    def can_user_reserve(self, user):
        if not self.requires_permission:
            return True
        
        if user.role in ['admin', 'safety_manager']:
            return True
        
        return False

class EquipmentReservation(db.Model):
    __tablename__ = 'equipment_reservations'
    
    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('safety_equipment.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    purpose = db.Column(db.Text)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), default='pending')
    qr_code = db.Column(db.String(100), unique=True)
    actual_start_time = db.Column(db.DateTime)
    actual_end_time = db.Column(db.DateTime)
    usage_minutes = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    STATUS = {
        'pending': '待确认',
        'confirmed': '已确认',
        'in_use': '使用中',
        'completed': '已完成',
        'cancelled': '已取消',
        'no_show': '未到场'
    }
    
    usage_log = db.relationship('EquipmentUsageLog', backref='reservation', uselist=False)
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def get_duration_minutes(self):
        return int((self.end_time - self.start_time).total_seconds() / 60)
    
    def is_active(self):
        return self.status in ['confirmed', 'in_use']
    
    def scan_qr_to_start(self):
        if self.status != 'confirmed':
            return False
        
        now = datetime.utcnow()
        if now < self.start_time:
            return False
        
        self.status = 'in_use'
        self.actual_start_time = now
        self.equipment.status = 'in_use'
        
        usage_log = EquipmentUsageLog(
            equipment_id=self.equipment_id,
            reservation_id=self.id,
            user_id=self.user_id,
            start_time=now,
            status='in_use'
        )
        db.session.add(usage_log)
        
        return True
    
    def scan_qr_to_end(self):
        if self.status != 'in_use':
            return False
        
        now = datetime.utcnow()
        self.status = 'completed'
        self.actual_end_time = now
        self.usage_minutes = int((now - self.actual_start_time).total_seconds() / 60)
        self.equipment.status = 'available'
        
        if self.usage_log:
            self.usage_log.end_time = now
            self.usage_log.usage_minutes = self.usage_minutes
            self.usage_log.status = 'completed'
        
        return True

class EquipmentUsageLog(db.Model):
    __tablename__ = 'equipment_usage_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('safety_equipment.id'), nullable=False)
    reservation_id = db.Column(db.Integer, db.ForeignKey('equipment_reservations.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    start_time = db.Column(db.DateTime, default=datetime.utcnow)
    end_time = db.Column(db.DateTime)
    usage_minutes = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='in_use')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    STATUS = {
        'in_use': '使用中',
        'completed': '已完成'
    }
    
    user = db.relationship('User', backref='usage_logs')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')

class EquipmentPurchase(db.Model):
    __tablename__ = 'equipment_purchases'
    
    id = db.Column(db.Integer, primary_key=True)
    budget_id = db.Column(db.Integer, db.ForeignKey('safety_budgets.id'))
    requested_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    equipment_name = db.Column(db.String(200), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    unit_price = db.Column(db.Float, default=0.0)
    amount = db.Column(db.Float, default=0.0)
    purpose = db.Column(db.Text)
    supplier = db.Column(db.String(200))
    status = db.Column(db.String(20), default='pending')
    approved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    approved_at = db.Column(db.DateTime)
    review_comments = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    STATUS = {
        'pending': '待审批',
        'approved': '已批准',
        'rejected': '已拒绝',
        'purchased': '已采购',
        'delivered': '已交付'
    }
    
    requested_by = db.relationship('User', backref='requested_purchases')
    approved_by = db.relationship('User', backref='approved_purchases')
    
    def get_status_name(self):
        return self.STATUS.get(self.status, '未知状态')
    
    def calculate_amount(self):
        self.amount = self.quantity * self.unit_price
        return self.amount
    
    def can_approve(self, user):
        if not user.has_permission('approve_purchase'):
            return False
        
        if self.status != 'pending':
            return False
        
        return True
    
    def approve(self, user):
        if not self.can_approve(user):
            return False
        
        lab = Laboratory.query.filter(
            Laboratory.members.any(id=self.requested_by_id)
        ).first()
        
        if not lab or not lab.budget:
            self.status = 'rejected'
            self.review_comments = '实验室预算未设置'
            return False
        
        if self.amount > lab.budget.get_available_amount():
            self.status = 'rejected'
            self.review_comments = '预算不足'
            return False
        
        self.status = 'approved'
        self.approved_by_id = user.id
        self.approved_at = datetime.utcnow()
        
        if lab.budget.add_purchase(self):
            return True
        
        return False

class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    notification_type = db.Column(db.String(50), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    related_type = db.Column(db.String(50))
    related_id = db.Column(db.Integer)
    priority = db.Column(db.String(20), default='normal')
    is_read = db.Column(db.Boolean, default=False)
    read_at = db.Column(db.DateTime)
    is_sent_via_email = db.Column(db.Boolean, default=False)
    sent_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    NOTIFICATION_TYPES = {
        'training_expiry': '培训到期提醒',
        'rectification_overdue': '整改逾期提醒',
        'inspection_due': '检查待办提醒',
        'hazard_reported': '隐患上报通知',
        'rectification_assigned': '整改任务分配',
        'review_required': '待审核提醒',
        'reservation_confirmed': '预约确认',
        'reservation_reminder': '预约提醒',
        'budget_warning': '预算预警',
        'system': '系统通知'
    }
    
    PRIORITY = {
        'low': '低',
        'normal': '中',
        'high': '高',
        'urgent': '紧急'
    }
    
    def get_type_name(self):
        return self.NOTIFICATION_TYPES.get(self.notification_type, '未知类型')
    
    def get_priority_name(self):
        return self.PRIORITY.get(self.priority, '普通')
    
    def mark_as_read(self):
        self.is_read = True
        self.read_at = datetime.utcnow()
    
    def mark_as_sent(self):
        self.is_sent_via_email = True
        self.sent_at = datetime.utcnow()

class SafetyTrainingType(db.Model):
    __tablename__ = 'safety_training_types'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    description = db.Column(db.Text)
    validity_days = db.Column(db.Integer, default=365)
    is_required = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user_trainings = db.relationship('UserSafetyTraining', backref='training_type', lazy='dynamic')

class UserSafetyTraining(db.Model):
    __tablename__ = 'user_safety_trainings'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    training_type_id = db.Column(db.Integer, db.ForeignKey('safety_training_types.id'), nullable=False)
    training_date = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    is_completed = db.Column(db.Boolean, default=False)
    score = db.Column(db.Float)
    certificate_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def is_expired(self):
        if not self.is_completed or not self.completed_at:
            return True
        
        training_type = SafetyTrainingType.query.get(self.training_type_id)
        if not training_type or not training_type.validity_days:
            return False
        
        expiration_date = self.completed_at + timedelta(days=training_type.validity_days)
        return datetime.utcnow() > expiration_date

class HazardPhoto(db.Model):
    __tablename__ = 'hazard_photos'
    
    id = db.Column(db.Integer, primary_key=True)
    hazard_id = db.Column(db.Integer, db.ForeignKey('hazards.id'), nullable=False)
    photo_url = db.Column(db.String(500), nullable=False)
    description = db.Column(db.String(200))
    photo_type = db.Column(db.String(20), default='before')
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    PHOTO_TYPES = {
        'before': '整改前',
        'during': '整改中',
        'after': '整改后'
    }
    
    uploaded_by = db.relationship('User', backref='uploaded_hazard_photos')

class SubmissionPhoto(db.Model):
    __tablename__ = 'submission_photos'
    
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('hazard_submissions.id'), nullable=False)
    photo_url = db.Column(db.String(500), nullable=False)
    description = db.Column(db.String(200))
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    uploaded_by = db.relationship('User', backref='uploaded_submission_photos')

class RectificationPhoto(db.Model):
    __tablename__ = 'rectification_photos'
    
    id = db.Column(db.Integer, primary_key=True)
    rectification_id = db.Column(db.Integer, db.ForeignKey('rectifications.id'), nullable=False)
    photo_url = db.Column(db.String(500), nullable=False)
    description = db.Column(db.String(200))
    photo_type = db.Column(db.String(20), default='during')
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    PHOTO_TYPES = {
        'before': '整改前',
        'during': '整改中',
        'after': '整改后'
    }
    
    uploaded_by = db.relationship('User', backref='uploaded_rectification_photos')
