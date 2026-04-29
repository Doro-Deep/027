"""
视频音频批量转码平台 - API蓝图
提供RESTful API接口
"""
from flask import Blueprint

api = Blueprint('api', __name__)

from app.api import routes
