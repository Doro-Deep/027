"""
视频音频批量转码平台 - Flask应用初始化
"""
import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_socketio import SocketIO
from flask_wtf.csrf import CSRFProtect
from flask_migrate import Migrate
from config import config


db = SQLAlchemy()
login_manager = LoginManager()
socketio = SocketIO()
csrf = CSRFProtect()
migrate = Migrate()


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
    
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    
    login_manager.login_view = 'auth.login'
    login_manager.login_message = '请先登录以访问此页面。'
    login_manager.login_message_category = 'warning'
    login_manager.session_protection = 'strong'
    
    socketio.init_app(
        app,
        async_mode=app.config.get('SOCKETIO_ASYNC_MODE', 'eventlet'),
        cors_allowed_origins=app.config.get('SOCKETIO_CORS_ALLOWED_ORIGINS', '*'),
        logger=False,
        engineio_logger=False
    )
    
    from app.main import main as main_blueprint
    app.register_blueprint(main_blueprint)
    
    from app.auth import auth as auth_blueprint
    app.register_blueprint(auth_blueprint, url_prefix='/auth')
    
    from app.api import api as api_blueprint
    app.register_blueprint(api_blueprint, url_prefix='/api')
    csrf.exempt(api_blueprint)
    
    register_error_handlers(app)
    
    init_task_manager(app)
    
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


def init_task_manager(app):
    """
    初始化任务管理器并挂载到app对象
    """
    from app.core.task_manager import TaskManager
    app.task_manager = TaskManager(app, socketio)


def get_task_manager():
    """
    获取当前应用的任务管理器实例
    使用方式: from app import get_task_manager; tm = get_task_manager()
    """
    from flask import current_app
    return getattr(current_app, 'task_manager', None)


@login_manager.user_loader
def load_user(user_id):
    """
    Flask-Login用户加载回调
    使用延迟导入避免循环依赖
    """
    from models import User
    return User.query.get(int(user_id))
