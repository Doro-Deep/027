"""
视频音频批量转码平台 - 认证蓝图
处理用户登录、注册、权限管理
"""
from flask import Blueprint

auth = Blueprint('auth', __name__)

from app.auth import routes
