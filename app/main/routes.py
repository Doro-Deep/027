"""
视频音频批量转码平台 - 主路由
处理主要页面和功能
"""
import os
from datetime import datetime
from flask import render_template, request, redirect, url_for, flash, \
    send_from_directory, current_app, jsonify
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app import db, get_task_manager
from app.main import main
from models import Task, TaskHistory, User
from config import Config
from app.core.transcoder import Transcoder


def allowed_file(filename):
    """检查文件类型是否允许"""
    if '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].lower()
    return ext in Config.ALLOWED_EXTENSIONS


def get_file_type(filename):
    """获取文件类型（视频/音频）"""
    ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
    if ext in Config.ALLOWED_VIDEO_EXTENSIONS:
        return 'video'
    return 'audio'


@main.route('/')
@main.route('/index')
@login_required
def index():
    """首页 - 仪表盘"""
    # 统计数据
    total_tasks = Task.query.filter_by(user_id=current_user.id).count()
    completed_tasks = Task.query.filter_by(
        user_id=current_user.id,
        status=Config.TASK_STATUS_COMPLETED
    ).count()
    pending_tasks = Task.query.filter_by(
        user_id=current_user.id,
        status=Config.TASK_STATUS_QUEUED
    ).count() + Task.query.filter_by(
        user_id=current_user.id,
        status=Config.TASK_STATUS_PROCESSING
    ).count()
    failed_tasks = Task.query.filter_by(
        user_id=current_user.id,
        status=Config.TASK_STATUS_FAILED
    ).count()
    
    # 最近任务
    recent_tasks = Task.query.filter_by(
        user_id=current_user.id
    ).order_by(Task.created_at.desc()).limit(5).all()
    
    # 支持的格式
    supported_formats = Transcoder.get_supported_formats()
    supported_video_codecs = Transcoder.get_supported_video_codecs()
    supported_audio_codecs = Transcoder.get_supported_audio_codecs()
    
    return render_template(
        'dashboard.html',
        title='仪表盘',
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        failed_tasks=failed_tasks,
        recent_tasks=recent_tasks,
        supported_formats=supported_formats,
        supported_video_codecs=supported_video_codecs,
        supported_audio_codecs=supported_audio_codecs,
        default_video_codec=Config.DEFAULT_VIDEO_CODEC,
        default_audio_codec=Config.DEFAULT_AUDIO_CODEC,
        default_video_quality=Config.DEFAULT_VIDEO_QUALITY,
        default_audio_quality=Config.DEFAULT_AUDIO_QUALITY
    )


@main.route('/upload', methods=['POST'])
@login_required
def upload():
    """上传文件并创建转码任务"""
    if 'files[]' not in request.files:
        flash('没有选择文件', 'danger')
        return redirect(url_for('main.index'))
    
    files = request.files.getlist('files[]')
    if not files or files[0].filename == '':
        flash('没有选择文件', 'danger')
        return redirect(url_for('main.index'))
    
    # 获取转码参数
    target_format = request.form.get('target_format', 'mp4').lower()
    video_codec = request.form.get('video_codec', Config.DEFAULT_VIDEO_CODEC)
    audio_codec = request.form.get('audio_codec', Config.DEFAULT_AUDIO_CODEC)
    video_quality = request.form.get('video_quality', type=int, default=Config.DEFAULT_VIDEO_QUALITY)
    audio_bitrate = request.form.get('audio_bitrate', f'{Config.DEFAULT_AUDIO_QUALITY}k')
    video_resolution = request.form.get('video_resolution', '')
    video_fps = request.form.get('video_fps', type=int, default=0)
    audio_channels = request.form.get('audio_channels', type=int, default=0)
    audio_sample_rate = request.form.get('audio_sample_rate', type=int, default=0)
    
    uploaded_count = 0
    failed_count = 0
    
    upload_folder = current_app.config['UPLOAD_FOLDER']
    
    for file in files:
        if file and file.filename and allowed_file(file.filename):
            try:
                # 保存文件
                filename = secure_filename(file.filename)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                base_name, ext = os.path.splitext(filename)
                unique_filename = f"{base_name}_{timestamp}{ext}"
                file_path = os.path.join(upload_folder, unique_filename)
                
                # 确保目录存在
                os.makedirs(upload_folder, exist_ok=True)
                file.save(file_path)
                
                # 获取文件信息
                transcoder = Transcoder(
                    current_app.config['FFMPEG_PATH'],
                    current_app.config['FFPROBE_PATH']
                )
                try:
                    media_info = transcoder.get_media_info(file_path)
                    file_size = media_info['size']
                    duration = media_info['duration']
                except Exception:
                    file_size = os.path.getsize(file_path)
                    duration = 0
                
                # 创建任务
                task = Task(
                    task_name=f"转码: {file.filename}",
                    user_id=current_user.id,
                    source_filename=file.filename,
                    source_path=file_path,
                    source_size=file_size,
                    source_duration=duration,
                    target_format=target_format,
                    video_codec=video_codec,
                    audio_codec=audio_codec,
                    video_quality=video_quality,
                    audio_bitrate=audio_bitrate,
                    video_resolution=video_resolution if video_resolution else None,
                    video_fps=video_fps if video_fps > 0 else None,
                    audio_channels=audio_channels if audio_channels > 0 else None,
                    audio_sample_rate=audio_sample_rate if audio_sample_rate > 0 else None,
                    status=Config.TASK_STATUS_PENDING
                )
                
                db.session.add(task)
                db.session.commit()
                
                # 提交到任务队列
                get_task_manager().submit_task(task)
                uploaded_count += 1
                
            except Exception as e:
                db.session.rollback()
                failed_count += 1
                current_app.logger.error(f"上传文件失败: {str(e)}")
    
    if uploaded_count > 0:
        flash(f'成功上传 {uploaded_count} 个文件，任务已添加到队列', 'success')
    if failed_count > 0:
        flash(f'{failed_count} 个文件上传失败', 'danger')
    
    return redirect(url_for('main.tasks'))


@main.route('/tasks')
@login_required
def tasks():
    """任务列表页面"""
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')
    
    # 构建查询
    query = Task.query
    
    # 权限检查：管理员可以查看所有任务，普通用户只能查看自己的
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    
    # 状态过滤
    if status_filter:
        query = query.filter_by(status=status_filter)
    
    # 排序
    query = query.order_by(Task.created_at.desc())
    
    # 分页
    pagination = query.paginate(page=page, per_page=10, error_out=False)
    tasks_list = pagination.items
    
    # 状态选项
    status_options = [
        ('', '全部状态'),
        (Config.TASK_STATUS_PENDING, '待处理'),
        (Config.TASK_STATUS_QUEUED, '队列中'),
        (Config.TASK_STATUS_PROCESSING, '处理中'),
        (Config.TASK_STATUS_COMPLETED, '已完成'),
        (Config.TASK_STATUS_FAILED, '失败'),
        (Config.TASK_STATUS_CANCELLED, '已取消'),
    ]
    
    return render_template(
        'tasks.html',
        title='任务列表',
        tasks=tasks_list,
        pagination=pagination,
        status_filter=status_filter,
        status_options=status_options,
        Config=Config
    )


@main.route('/task/<int:task_id>')
@login_required
def task_detail(task_id):
    """任务详情页面"""
    task = Task.query.get_or_404(task_id)
    
    # 权限检查
    if not current_user.can_view_task(task):
        flash('您没有权限查看此任务', 'danger')
        return redirect(url_for('main.tasks'))
    
    # 获取历史记录
    histories = TaskHistory.query.filter_by(task_id=task.id).order_by(
        TaskHistory.created_at.desc()
    ).all()
    
    # 获取任务所有者信息
    owner = User.query.get(task.user_id)
    
    return render_template(
        'task_detail.html',
        title=f'任务详情 - {task.task_name}',
        task=task,
        histories=histories,
        owner=owner,
        Config=Config
    )


@main.route('/task/<int:task_id>/cancel', methods=['POST'])
@login_required
def cancel_task(task_id):
    """取消任务"""
    task = Task.query.get_or_404(task_id)
    
    # 权限检查
    if not current_user.can_manage_task(task):
        flash('您没有权限操作此任务', 'danger')
        return redirect(url_for('main.tasks'))
    
    # 执行取消
    if get_task_manager().cancel_task(task_id, current_user.id):
        flash('任务已取消', 'info')
    else:
        flash('无法取消此任务（任务可能已完成或已取消）', 'warning')
    
    return redirect(url_for('main.task_detail', task_id=task_id))


@main.route('/task/<int:task_id>/retry', methods=['POST'])
@login_required
def retry_task(task_id):
    """重试任务"""
    task = Task.query.get_or_404(task_id)
    
    # 权限检查
    if not current_user.can_manage_task(task):
        flash('您没有权限操作此任务', 'danger')
        return redirect(url_for('main.tasks'))
    
    # 执行重试
    if get_task_manager().retry_task(task_id, current_user.id):
        flash('任务已添加到队列等待重试', 'info')
    else:
        flash('无法重试此任务（任务可能仍在执行）', 'warning')
    
    return redirect(url_for('main.task_detail', task_id=task_id))


@main.route('/task/<int:task_id>/archive', methods=['POST'])
@login_required
def archive_task(task_id):
    """归档任务"""
    task = Task.query.get_or_404(task_id)
    category = request.form.get('category', '默认分类')
    
    # 权限检查
    if not current_user.can_manage_task(task):
        flash('您没有权限操作此任务', 'danger')
        return redirect(url_for('main.tasks'))
    
    # 执行归档
    if get_task_manager().archive_task(task_id, category, current_user.id):
        flash('任务已归档', 'info')
    else:
        flash('无法归档此任务（任务可能仍在执行）', 'warning')
    
    return redirect(url_for('main.task_detail', task_id=task_id))


@main.route('/task/<int:task_id>/delete', methods=['POST'])
@login_required
def delete_task(task_id):
    """删除任务"""
    task = Task.query.get_or_404(task_id)
    
    # 权限检查
    if not current_user.can_manage_task(task):
        flash('您没有权限删除此任务', 'danger')
        return redirect(url_for('main.tasks'))
    
    # 只能删除已完成、失败或取消的任务
    if task.status in [Config.TASK_STATUS_QUEUED, Config.TASK_STATUS_PROCESSING]:
        flash('不能删除正在执行的任务，请先取消', 'danger')
        return redirect(url_for('main.task_detail', task_id=task_id))
    
    try:
        # 删除源文件
        if task.source_path and os.path.exists(task.source_path):
            os.remove(task.source_path)
        
        # 删除目标文件
        if task.target_path and os.path.exists(task.target_path):
            os.remove(task.target_path)
        
        # 删除数据库记录
        db.session.delete(task)
        db.session.commit()
        
        flash('任务已删除', 'info')
        
    except Exception as e:
        db.session.rollback()
        flash(f'删除任务失败: {str(e)}', 'danger')
    
    return redirect(url_for('main.tasks'))


@main.route('/archive')
@login_required
def archive():
    """归档任务列表"""
    page = request.args.get('page', 1, type=int)
    category_filter = request.args.get('category', '')
    
    # 构建查询
    query = Task.query.filter_by(is_archived=True)
    
    # 权限检查
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    
    # 分类过滤
    if category_filter:
        query = query.filter_by(archive_category=category_filter)
    
    # 排序
    query = query.order_by(Task.created_at.desc())
    
    # 分页
    pagination = query.paginate(page=page, per_page=10, error_out=False)
    archived_tasks = pagination.items
    
    # 获取所有分类
    category_query = Task.query.filter_by(is_archived=True)
    if not current_user.is_admin:
        category_query = category_query.filter_by(user_id=current_user.id)
    categories = category_query.with_entities(Task.archive_category).distinct().all()
    category_options = [('', '全部分类')] + [(c[0], c[0]) for c in categories]
    
    return render_template(
        'archive.html',
        title='归档管理',
        tasks=archived_tasks,
        pagination=pagination,
        category_filter=category_filter,
        category_options=category_options
    )


@main.route('/history')
@login_required
def history():
    """任务历史记录"""
    page = request.args.get('page', 1, type=int)
    
    # 构建查询
    query = TaskHistory.query
    
    # 权限检查：管理员可以查看所有，普通用户只能查看自己的
    if not current_user.is_admin:
        # 获取用户自己的任务ID列表
        user_task_ids = Task.query.with_entities(Task.id).filter_by(
            user_id=current_user.id
        ).all()
        user_task_ids = [tid[0] for tid in user_task_ids]
        query = query.filter(TaskHistory.task_id.in_(user_task_ids))
    
    # 排序
    query = query.order_by(TaskHistory.created_at.desc())
    
    # 分页
    pagination = query.paginate(page=page, per_page=20, error_out=False)
    histories = pagination.items
    
    # 获取相关任务信息
    task_ids = list(set([h.task_id for h in histories]))
    tasks_dict = {t.id: t for t in Task.query.filter(Task.id.in_(task_ids)).all()}
    
    # 获取操作者信息
    operator_ids = list(set([h.operator_id for h in histories if h.operator_id]))
    operators_dict = {u.id: u for u in User.query.filter(User.id.in_(operator_ids)).all()}
    
    return render_template(
        'history.html',
        title='操作历史',
        histories=histories,
        pagination=pagination,
        tasks_dict=tasks_dict,
        operators_dict=operators_dict
    )


@main.route('/download/<filename>')
@login_required
def download(filename):
    """下载输出文件"""
    # 安全检查：防止路径遍历
    if '..' in filename or filename.startswith('/'):
        flash('无效的文件名', 'danger')
        return redirect(url_for('main.tasks'))
    
    # 查找对应的任务
    task = Task.query.filter_by(target_filename=filename).first()
    
    if not task:
        # 也可能是源文件
        task = Task.query.filter_by(source_filename=filename).first()
        if not task:
            flash('文件不存在', 'danger')
            return redirect(url_for('main.tasks'))
        file_path = task.source_path
    else:
        # 权限检查
        if not current_user.can_view_task(task):
            flash('您没有权限下载此文件', 'danger')
            return redirect(url_for('main.tasks'))
        file_path = task.target_path
    
    if not file_path or not os.path.exists(file_path):
        flash('文件不存在', 'danger')
        return redirect(url_for('main.tasks'))
    
    directory = os.path.dirname(file_path)
    basename = os.path.basename(file_path)
    
    return send_from_directory(directory, basename, as_attachment=True)


@main.route('/monitor')
@login_required
def monitor():
    """实时监控页面"""
    # 获取运行中的任务
    query = Task.query.filter(
        Task.status.in_([
            Config.TASK_STATUS_QUEUED,
            Config.TASK_STATUS_PROCESSING,
            Config.TASK_STATUS_RETRYING
        ])
    )
    
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    
    running_tasks = query.order_by(Task.created_at.desc()).all()
    
    return render_template(
        'monitor.html',
        title='实时监控',
        running_tasks=running_tasks
    )
