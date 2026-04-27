import os
from app import create_app, db
from app.models import (
    User, Laboratory, SafetyBudget, SafetyInspectionItem,
    SafetyTrainingType
)
from flask_migrate import Migrate

app = create_app(os.getenv('FLASK_CONFIG') or 'default')
migrate = Migrate(app, db)

@app.shell_context_processor
def make_shell_context():
    return dict(
        db=db,
        User=User,
        Laboratory=Laboratory,
        SafetyBudget=SafetyBudget,
        SafetyInspectionItem=SafetyInspectionItem,
        SafetyTrainingType=SafetyTrainingType
    )

@app.cli.command("init-db")
def init_db():
    db.create_all()
    print('数据库表创建完成！')

@app.cli.command("seed-data")
def seed_data():
    print('开始初始化基础数据...')
    
    lab1 = Laboratory(
        name='化学实验室A',
        code='CHEM-LAB-A',
        category='chemistry',
        location='实验楼1层101室',
        description='主要进行有机化学、无机化学实验',
        is_active=True
    )
    db.session.add(lab1)
    
    lab2 = Laboratory(
        name='生物实验室B',
        code='BIO-LAB-B',
        category='biology',
        location='实验楼2层202室',
        description='主要进行分子生物学、微生物学实验',
        is_active=True
    )
    db.session.add(lab2)
    
    lab3 = Laboratory(
        name='物理实验室C',
        code='PHY-LAB-C',
        category='physics',
        location='实验楼3层303室',
        description='主要进行物理实验',
        is_active=True
    )
    db.session.add(lab3)
    
    db.session.commit()
    print('实验室数据初始化完成！')
    
    admin = User(
        username='admin',
        email='admin@lab.example.com',
        real_name='系统管理员',
        phone='13800138000',
        role='admin',
        is_active=True
    )
    admin.set_password('admin123')
    db.session.add(admin)
    
    safety_manager = User(
        username='safety_manager',
        email='manager@lab.example.com',
        real_name='张主管',
        phone='13800138001',
        role='safety_manager',
        laboratory_id=lab1.id,
        is_active=True
    )
    safety_manager.set_password('123456')
    db.session.add(safety_manager)
    
    safety_officer = User(
        username='safety_officer',
        email='officer@lab.example.com',
        real_name='李安全员',
        phone='13800138002',
        role='safety_officer',
        laboratory_id=lab1.id,
        is_active=True
    )
    safety_officer.set_password('123456')
    db.session.add(safety_officer)
    
    staff = User(
        username='staff',
        email='staff@lab.example.com',
        real_name='王员工',
        phone='13800138003',
        role='staff',
        laboratory_id=lab1.id,
        is_active=True
    )
    staff.set_password('123456')
    db.session.add(staff)
    
    db.session.commit()
    print('用户数据初始化完成！')
    
    inspection_items = [
        {'category': 'fire_safety', 'title': '灭火器检查', 'description': '检查灭火器是否过期、压力正常', 'standard': '灭火器在有效期内，压力指针在绿色区域'},
        {'category': 'fire_safety', 'title': '消防通道', 'description': '检查消防通道是否畅通', 'standard': '消防通道无杂物堆积，保持畅通'},
        {'category': 'fire_safety', 'title': '应急照明', 'description': '检查应急照明是否正常', 'standard': '应急照明正常工作'},
        {'category': 'chemical_safety', 'title': '化学品储存', 'description': '检查化学品储存是否规范', 'standard': '化学品分类存放，标识清晰'},
        {'category': 'chemical_safety', 'title': 'MSDS资料', 'description': '检查化学品MSDS是否齐全', 'standard': '所有化学品都有对应的MSDS资料'},
        {'category': 'chemical_safety', 'title': '通风橱使用', 'description': '检查通风橱使用是否规范', 'standard': '通风橱正常运行，使用记录完整'},
        {'category': 'equipment_safety', 'title': '电气设备', 'description': '检查电气设备是否安全', 'standard': '电气设备接地良好，无裸露电线'},
        {'category': 'equipment_safety', 'title': '压力容器', 'description': '检查压力容器是否安全', 'standard': '压力容器在检验有效期内，安全阀正常'},
        {'category': 'personal_protection', 'title': 'PPE配备', 'description': '检查个人防护用品是否配备齐全', 'standard': '配备必要的护目镜、手套、防护服等'},
        {'category': 'personal_protection', 'title': 'PPE使用', 'description': '检查人员是否正确使用PPE', 'standard': '实验人员正确佩戴和使用PPE'},
        {'category': 'waste_disposal', 'title': '废弃物存放', 'description': '检查废弃物存放是否规范', 'standard': '废弃物分类存放，标识清晰'},
        {'category': 'waste_disposal', 'title': '废弃物处理记录', 'description': '检查废弃物处理记录是否完整', 'standard': '废弃物处理记录完整，有交接签字'},
        {'category': 'emergency_equipment', 'title': '洗眼器', 'description': '检查洗眼器是否正常', 'standard': '洗眼器正常工作，定期测试记录完整'},
        {'category': 'emergency_equipment', 'title': '安全淋浴', 'description': '检查安全淋浴是否正常', 'standard': '安全淋浴正常工作，定期测试记录完整'},
        {'category': 'emergency_equipment', 'title': '急救箱', 'description': '检查急救箱是否齐全', 'standard': '急救箱物品齐全，在有效期内'}
    ]
    
    for item in inspection_items:
        inspection_item = SafetyInspectionItem(
            category=item['category'],
            title=item['title'],
            description=item['description'],
            standard=item['standard'],
            is_active=True
        )
        db.session.add(inspection_item)
    
    db.session.commit()
    print('安全检查项目初始化完成！')
    
    training_types = [
        {'name': '基础安全培训', 'code': 'BASIC-SAFETY', 'description': '实验室基础安全知识培训', 'validity_days': 365, 'is_required': True},
        {'name': '化学品安全培训', 'code': 'CHEM-SAFETY', 'description': '化学品安全使用和处理培训', 'validity_days': 365, 'is_required': True},
        {'name': '消防安全培训', 'code': 'FIRE-SAFETY', 'description': '消防安全知识和灭火器使用培训', 'validity_days': 365, 'is_required': True},
        {'name': '应急救援培训', 'code': 'EMERGENCY-RESCUE', 'description': '应急救援和急救知识培训', 'validity_days': 730, 'is_required': False}
    ]
    
    for tt in training_types:
        training_type = SafetyTrainingType(
            name=tt['name'],
            code=tt['code'],
            description=tt['description'],
            validity_days=tt['validity_days'],
            is_required=tt['is_required']
        )
        db.session.add(training_type)
    
    db.session.commit()
    print('安全培训类型初始化完成！')
    
    from datetime import datetime
    budget1 = SafetyBudget(
        laboratory_id=lab1.id,
        year=datetime.now().year,
        total_amount=100000.0,
        used_amount=0.0,
        frozen_amount=0.0
    )
    db.session.add(budget1)
    
    budget2 = SafetyBudget(
        laboratory_id=lab2.id,
        year=datetime.now().year,
        total_amount=80000.0,
        used_amount=0.0,
        frozen_amount=0.0
    )
    db.session.add(budget2)
    
    budget3 = SafetyBudget(
        laboratory_id=lab3.id,
        year=datetime.now().year,
        total_amount=50000.0,
        used_amount=0.0,
        frozen_amount=0.0
    )
    db.session.add(budget3)
    
    db.session.commit()
    print('安全预算初始化完成！')
    
    print('\n基础数据初始化完成！')
    print('\n默认账号：')
    print('  管理员: admin / admin123')
    print('  安全主管: safety_manager / 123456')
    print('  安全员: safety_officer / 123456')
    print('  普通员工: staff / 123456')

@app.cli.command("create-admin")
def create_admin():
    import getpass
    username = input('请输入管理员用户名: ')
    email = input('请输入管理员邮箱: ')
    real_name = input('请输入管理员真实姓名: ')
    password = getpass.getpass('请输入管理员密码: ')
    password2 = getpass.getpass('请再次输入密码: ')
    
    if password != password2:
        print('两次输入的密码不一致！')
        return
    
    if User.query.filter_by(username=username).first():
        print('用户名已存在！')
        return
    
    if User.query.filter_by(email=email).first():
        print('邮箱已存在！')
        return
    
    admin = User(
        username=username,
        email=email,
        real_name=real_name,
        role='admin',
        is_active=True
    )
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()
    
    print(f'管理员账户 {username} 创建成功！')

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
