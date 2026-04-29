"""
视频音频批量转码平台 - 主蓝图
包含主要的页面路由和功能
"""
from flask import Blueprint

main = Blueprint('main', __name__)

from app.main import routes
