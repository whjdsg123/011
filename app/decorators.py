from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user

def permission_required(permission):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('请先登录。', 'warning')
                return redirect(url_for('auth.login'))
            if not current_user.has_permission(permission):
                flash('您没有权限执行此操作。', 'danger')
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def admin_required(f):
    return permission_required('administer_system')(f)

def safety_manager_required(f):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('请先登录。', 'warning')
                return redirect(url_for('auth.login'))
            if current_user.role not in ['safety_manager', 'admin']:
                flash('您需要安全主管权限才能执行此操作。', 'danger')
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator(f)

def safety_officer_required(f):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('请先登录。', 'warning')
                return redirect(url_for('auth.login'))
            if current_user.role not in ['safety_officer', 'safety_manager', 'admin']:
                flash('您需要安全员权限才能执行此操作。', 'danger')
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator(f)
