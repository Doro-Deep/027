"""
视频音频批量转码平台 - API路由
提供RESTful API接口
"""
from flask import jsonify, request, current_app
from flask_login import login_required, current_user
from flask_wtf.csrf import generate_csrf

from app import db, get_task_manager
from app.api import api
from models import Task, TaskHistory, User
from config import Config
from app.core.transcoder import Transcoder


@api.route('/csrf-token')
def get_csrf_token():
    """获取CSRF令牌"""
    return jsonify({'csrf_token': generate_csrf()})


@api.route('/tasks', methods=['GET'])
@login_required
def get_tasks():
    """获取任务列表API"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    status = request.args.get('status', '')
    include_archived = request.args.get('include_archived', 'false').lower() == 'true'
    
    # 构建查询
    query = Task.query
    
    # 权限检查
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    
    # 状态过滤
    if status:
        query = query.filter_by(status=status)
    
    # 归档过滤
    if not include_archived:
        query = query.filter_by(is_archived=False)
    
    # 排序
    query = query.order_by(Task.created_at.desc())
    
    # 分页
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    
    return jsonify({
        'success': True,
        'data': {
            'tasks': [t.to_dict() for t in pagination.items],
            'total': pagination.total,
            'pages': pagination.pages,
            'current_page': page
        }
    })


@api.route('/tasks/<int:task_id>', methods=['GET'])
@login_required
def get_task(task_id):
    """获取单个任务详情API"""
    task = Task.query.get(task_id)
    
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404
    
    # 权限检查
    if not current_user.can_view_task(task):
        return jsonify({'success': False, 'error': '无权限访问此任务'}), 403
    
    # 获取历史记录
    histories = TaskHistory.query.filter_by(task_id=task.id).order_by(
        TaskHistory.created_at.desc()
    ).all()
    
    return jsonify({
        'success': True,
        'data': {
            'task': task.to_dict(include_details=True),
            'histories': [h.to_dict() for h in histories]
        }
    })


@api.route('/tasks/<int:task_id>/cancel', methods=['POST'])
@login_required
def cancel_task_api(task_id):
    """取消任务API"""
    task = Task.query.get(task_id)
    
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404
    
    if not current_user.can_manage_task(task):
        return jsonify({'success': False, 'error': '无权限操作此任务'}), 403
    
    if get_task_manager().cancel_task(task_id, current_user.id):
        return jsonify({
            'success': True,
            'message': '任务已取消',
            'task': task.to_dict()
        })
    else:
        return jsonify({
            'success': False,
            'error': '无法取消此任务（任务可能已完成或已取消）'
        }), 400


@api.route('/tasks/<int:task_id>/retry', methods=['POST'])
@login_required
def retry_task_api(task_id):
    """重试任务API"""
    task = Task.query.get(task_id)
    
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404
    
    if not current_user.can_manage_task(task):
        return jsonify({'success': False, 'error': '无权限操作此任务'}), 403
    
    if get_task_manager().retry_task(task_id, current_user.id):
        return jsonify({
            'success': True,
            'message': '任务已添加到队列等待重试',
            'task': task.to_dict()
        })
    else:
        return jsonify({
            'success': False,
            'error': '无法重试此任务（任务可能仍在执行）'
        }), 400


@api.route('/tasks/<int:task_id>/archive', methods=['POST'])
@login_required
def archive_task_api(task_id):
    """归档任务API"""
    task = Task.query.get(task_id)
    
    if not task:
        return jsonify({'success': False, 'error': '任务不存在'}), 404
    
    if not current_user.can_manage_task(task):
        return jsonify({'success': False, 'error': '无权限操作此任务'}), 403
    
    data = request.get_json() or {}
    category = data.get('category', '默认分类')
    
    if get_task_manager().archive_task(task_id, category, current_user.id):
        return jsonify({
            'success': True,
            'message': '任务已归档',
            'task': task.to_dict()
        })
    else:
        return jsonify({
            'success': False,
            'error': '无法归档此任务（任务可能仍在执行）'
        }), 400


@api.route('/tasks/running', methods=['GET'])
@login_required
def get_running_tasks():
    """获取运行中的任务API"""
    query = Task.query.filter(
        Task.status.in_([
            Config.TASK_STATUS_QUEUED,
            Config.TASK_STATUS_PROCESSING,
            Config.TASK_STATUS_RETRYING
        ])
    )
    
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    
    tasks = query.order_by(Task.created_at.desc()).all()
    
    return jsonify({
        'success': True,
        'data': {
            'tasks': [t.to_dict() for t in tasks],
            'count': len(tasks)
        }
    })


@api.route('/stats', methods=['GET'])
@login_required
def get_stats():
    """获取统计数据API"""
    base_query = Task.query
    if not current_user.is_admin:
        base_query = base_query.filter_by(user_id=current_user.id)
    
    total = base_query.count()
    completed = base_query.filter_by(status=Config.TASK_STATUS_COMPLETED).count()
    pending = base_query.filter(
        Task.status.in_([Config.TASK_STATUS_QUEUED, Config.TASK_STATUS_PROCESSING])
    ).count()
    failed = base_query.filter_by(status=Config.TASK_STATUS_FAILED).count()
    archived = base_query.filter_by(is_archived=True).count()
    
    # 最近任务
    recent_tasks = base_query.order_by(Task.created_at.desc()).limit(5).all()
    
    return jsonify({
        'success': True,
        'data': {
            'total': total,
            'completed': completed,
            'pending': pending,
            'failed': failed,
            'archived': archived,
            'recent_tasks': [t.to_dict() for t in recent_tasks]
        }
    })


@api.route('/formats', methods=['GET'])
def get_supported_formats():
    """获取支持的格式列表API"""
    formats = Transcoder.get_supported_formats()
    
    return jsonify({
        'success': True,
        'data': {
            'formats': formats,
            'video_codecs': Transcoder.get_supported_video_codecs(),
            'audio_codecs': Transcoder.get_supported_audio_codecs()
        }
    })


@api.route('/ffmpeg/check', methods=['GET'])
@login_required
def check_ffmpeg():
    """检查FFmpeg可用性API"""
    transcoder = Transcoder(
        current_app.config.get('FFMPEG_PATH', 'ffmpeg'),
        current_app.config.get('FFPROBE_PATH', 'ffprobe')
    )
    
    available, message = transcoder.check_ffmpeg_available()
    
    return jsonify({
        'success': True,
        'data': {
            'available': available,
            'message': message,
            'ffmpeg_path': current_app.config.get('FFMPEG_PATH', 'ffmpeg'),
            'ffprobe_path': current_app.config.get('FFPROBE_PATH', 'ffprobe')
        }
    })


@api.route('/media/info', methods=['POST'])
@login_required
def get_media_info():
    """获取媒体文件信息API"""
    data = request.get_json() or {}
    file_path = data.get('file_path')
    
    if not file_path:
        return jsonify({'success': False, 'error': '未提供文件路径'}), 400
    
    try:
        transcoder = Transcoder(
            current_app.config.get('FFMPEG_PATH', 'ffmpeg'),
            current_app.config.get('FFPROBE_PATH', 'ffprobe')
        )
        
        info = transcoder.get_media_info(file_path)
        
        return jsonify({
            'success': True,
            'data': info
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
