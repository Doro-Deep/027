"""
视频音频批量转码平台 - 认证路由
处理用户登录、注册、权限管理
"""
from flask import render_template, redirect, request, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.urls import url_parse

from app import db
from app.auth import auth
from models import User
from config import Config


@auth.route('/login', methods=['GET', 'POST'])
def login():
    """用户登录页面"""
    # 如果已登录，重定向到首页
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = request.form.get('remember', 'off') == 'on'
        
        if not username or not password:
            flash('请输入用户名和密码', 'danger')
            return render_template('auth/login.html', title='登录')
        
        # 查找用户
        user = User.query.filter(
            (User.username == username) | (User.email == username)
        ).first()
        
        if user is None or not user.check_password(password):
            flash('用户名或密码错误', 'danger')
            return render_template('auth/login.html', title='登录')
        
        if not user.is_active:
            flash('您的账户已被禁用，请联系管理员', 'danger')
            return render_template('auth/login.html', title='登录')
        
        # 登录成功
        login_user(user, remember=remember)
        flash(f'欢迎回来，{user.username}！', 'success')
        
        # 处理重定向
        next_page = request.args.get('next')
        if not next_page or url_parse(next_page).netloc != '':
            next_page = url_for('main.index')
        
        return redirect(next_page)
    
    return render_template('auth/login.html', title='登录')


@auth.route('/logout')
@login_required
def logout():
    """用户登出"""
    logout_user()
    flash('您已成功登出', 'info')
    return redirect(url_for('auth.login'))


@auth.route('/register', methods=['GET', 'POST'])
def register():
    """用户注册页面"""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')
        
        # 验证输入
        errors = []
        
        if not username or len(username) < 3:
            errors.append('用户名至少需要3个字符')
        
        if not email or '@' not in email:
            errors.append('请输入有效的邮箱地址')
        
        if not password or len(password) < 6:
            errors.append('密码至少需要6个字符')
        
        if password != password_confirm:
            errors.append('两次输入的密码不一致')
        
        # 检查用户名是否已存在
        if User.query.filter_by(username=username).first():
            errors.append('用户名已被使用')
        
        # 检查邮箱是否已存在
        if User.query.filter_by(email=email).first():
            errors.append('邮箱已被注册')
        
        if errors:
            for error in errors:
                flash(error, 'danger')
            return render_template('auth/register.html', title='注册')
        
        # 创建新用户
        user = User(
            username=username,
            email=email,
            role=Config.ROLE_USER,
            is_active=True
        )
        user.set_password(password)
        
        try:
            db.session.add(user)
            db.session.commit()
            flash('注册成功！请使用新账户登录', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            db.session.rollback()
            flash(f'注册失败: {str(e)}', 'danger')
    
    return render_template('auth/register.html', title='注册')


@auth.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    """用户个人资料页面"""
    if request.method == 'POST':
        action = request.form.get('action', '')
        
        if action == 'update_info':
            # 更新个人信息
            email = request.form.get('email', '').strip()
            
            # 验证邮箱
            if not email or '@' not in email:
                flash('请输入有效的邮箱地址', 'danger')
            else:
                # 检查邮箱是否被其他用户使用
                existing = User.query.filter_by(email=email).first()
                if existing and existing.id != current_user.id:
                    flash('邮箱已被其他用户使用', 'danger')
                else:
                    current_user.email = email
                    try:
                        db.session.commit()
                        flash('个人信息已更新', 'success')
                    except Exception as e:
                        db.session.rollback()
                        flash(f'更新失败: {str(e)}', 'danger')
        
        elif action == 'change_password':
            # 修改密码
            old_password = request.form.get('old_password', '')
            new_password = request.form.get('new_password', '')
            confirm_password = request.form.get('confirm_password', '')
            
            if not current_user.check_password(old_password):
                flash('原密码错误', 'danger')
            elif not new_password or len(new_password) < 6:
                flash('新密码至少需要6个字符', 'danger')
            elif new_password != confirm_password:
                flash('两次输入的新密码不一致', 'danger')
            else:
                current_user.set_password(new_password)
                try:
                    db.session.commit()
                    flash('密码已修改', 'success')
                except Exception as e:
                    db.session.rollback()
                    flash(f'修改密码失败: {str(e)}', 'danger')
    
    return render_template(
        'auth/profile.html',
        title='个人资料',
        role_names=Config.ROLE_NAMES
    )


@auth.route('/users')
@login_required
def users():
    """用户管理页面（仅管理员可访问）"""
    if not current_user.is_admin:
        flash('您没有权限访问此页面', 'danger')
        return redirect(url_for('main.index'))
    
    page = request.args.get('page', 1, type=int)
    pagination = User.query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=10, error_out=False
    )
    users_list = pagination.items
    
    return render_template(
        'auth/users.html',
        title='用户管理',
        users=users_list,
        pagination=pagination,
        role_names=Config.ROLE_NAMES
    )


@auth.route('/user/<int:user_id>/toggle_active', methods=['POST'])
@login_required
def toggle_user_active(user_id):
    """切换用户激活状态"""
    if not current_user.is_admin:
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('main.index'))
    
    user = User.query.get_or_404(user_id)
    
    # 不能禁用自己
    if user.id == current_user.id:
        flash('不能禁用您自己的账户', 'danger')
        return redirect(url_for('auth.users'))
    
    user.is_active = not user.is_active
    try:
        db.session.commit()
        status = '已启用' if user.is_active else '已禁用'
        flash(f'用户 {user.username} {status}', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'操作失败: {str(e)}', 'danger')
    
    return redirect(url_for('auth.users'))


@auth.route('/user/<int:user_id>/change_role', methods=['POST'])
@login_required
def change_user_role(user_id):
    """修改用户角色"""
    if not current_user.is_admin:
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('main.index'))
    
    user = User.query.get_or_404(user_id)
    
    # 不能修改自己的角色
    if user.id == current_user.id:
        flash('不能修改您自己的角色', 'danger')
        return redirect(url_for('auth.users'))
    
    new_role = request.form.get('role', type=int)
    if new_role not in [Config.ROLE_USER, Config.ROLE_MODERATOR, Config.ROLE_ADMIN]:
        flash('无效的角色', 'danger')
        return redirect(url_for('auth.users'))
    
    user.role = new_role
    try:
        db.session.commit()
        flash(f'用户 {user.username} 角色已更新为 {Config.ROLE_NAMES[new_role]}', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'操作失败: {str(e)}', 'danger')
    
    return redirect(url_for('auth.users'))
