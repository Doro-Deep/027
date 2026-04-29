"""
视频音频批量转码平台 - Flask应用初始化
"""
import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_socketio import SocketIO
from flask_wtf.csrf import CSRFProtect
from config import config

# 初始化扩展
db = SQLAlchemy()
login_manager = LoginManager()
socketio = SocketIO()
csrf = CSRFProtect()

# 全局任务管理器实例
task_manager = None


def create_app(config_name=None):
    """
    应用工厂函数
    :param config_name: 配置名称
    :return: Flask应用实例
    """
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')
    
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    config[config_name].init_app(app)
    
    # 初始化扩展
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    
    # 配置Flask-Login
    login_manager.login_view = 'auth.login'
    login_manager.login_message = '请先登录以访问此页面。'
    login_manager.login_message_category = 'warning'
    login_manager.session_protection = 'strong'
    
    # 初始化SocketIO
    socketio.init_app(
        app,
        async_mode=app.config.get('SOCKETIO_ASYNC_MODE', 'eventlet'),
        cors_allowed_origins=app.config.get('SOCKETIO_CORS_ALLOWED_ORIGINS', '*'),
        logger=False,
        engineio_logger=False
    )
    
    # 注册蓝图
    from app.main import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    from app.auth import auth as auth_blueprint
    app.register_blueprint(auth_blueprint, url_prefix='/auth')
    
    from app.api import api as api_blueprint
    app.register_blueprint(api_blueprint, url_prefix='/api')
    
    # 注册错误处理器
    register_error_handlers(app)
    
    # 创建数据库表
    with app.app_context():
        db.create_all()
        # 初始化默认数据
        init_default_data()
    
    # 初始化任务管理器
    global task_manager
    from app.core.task_manager import TaskManager
    task_manager = TaskManager(app, socketio)
    
    return app


def register_error_handlers(app):
    """
    注册错误处理器
    """
    from flask import render_template, jsonify, request
    
    @app.errorhandler(403)
    def forbidden(e):
        if request.accept_mimetypes.accept_json and \
                not request.accept_mimetypes.accept_html:
            response = jsonify({'error': '禁止访问'})
            response.status_code = 403
            return response
        return render_template('errors/403.html'), 403
    
    @app.errorhandler(404)
    def page_not_found(e):
        if request.accept_mimetypes.accept_json and \
                not request.accept_mimetypes.accept_html:
            response = jsonify({'error': '页面未找到'})
            response.status_code = 404
            return response
        return render_template('errors/404.html'), 404
    
    @app.errorhandler(500)
    def internal_server_error(e):
        db.session.rollback()
        if request.accept_mimetypes.accept_json and \
                not request.accept_mimetypes.accept_html:
            response = jsonify({'error': '服务器内部错误'})
            response.status_code = 500
            return response
        return render_template('errors/500.html'), 500
    
    @app.errorhandler(413)
    def request_entity_too_large(e):
        from flask import flash, redirect, url_for
        flash('上传的文件太大了，请上传较小的文件。', 'danger')
        return redirect(url_for('main.index'))


def init_default_data():
    """
    初始化默认数据
    创建默认管理员账户
    """
    from models import User
    
    # 检查是否已有管理员
    admin = User.query.filter_by(role=3).first()
    if not admin:
        # 创建默认管理员
        admin = User(
            username='admin',
            email='admin@example.com',
            role=3,
            is_active=True
        )
        admin.set_password('admin123')
        db.session.add(admin)
        
        # 创建一个测试用户
        test_user = User(
            username='user',
            email='user@example.com',
            role=1,
            is_active=True
        )
        test_user.set_password('user123')
        db.session.add(test_user)
        
        db.session.commit()
        print("默认用户已创建:")
        print("  管理员: admin / admin123")
        print("  普通用户: user / user123")


@login_manager.user_loader
def load_user(user_id):
    """
    Flask-Login用户加载回调
    """
    from models import User
    return User.query.get(int(user_id))
