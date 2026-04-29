"""
视频音频批量转码平台 - 数据库模型
"""
from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db


class User(db.Model, UserMixin):
    """
    用户模型
    存储用户基本信息和权限级别
    """
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.Integer, default=1, nullable=False)  # 1: 普通用户, 2: 审核员, 3: 管理员
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    
    # 关联关系
    tasks = db.relationship('Task', backref='owner', lazy='dynamic', cascade='all, delete-orphan')
    task_histories = db.relationship('TaskHistory', backref='operator', lazy='dynamic')
    
    def set_password(self, password):
        """设置密码（哈希加密）"""
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        """验证密码"""
        return check_password_hash(self.password_hash, password)
    
    @property
    def is_admin(self):
        """是否为管理员"""
        return self.role == 3
    
    @property
    def is_moderator(self):
        """是否为审核员"""
        return self.role >= 2
    
    def can_manage_task(self, task):
        """
        检查用户是否可以管理特定任务
        管理员可以管理所有任务
        普通用户只能管理自己的任务
        """
        if self.is_admin:
            return True
        return task.user_id == self.id
    
    def can_view_task(self, task):
        """
        检查用户是否可以查看特定任务
        管理员和审核员可以查看所有任务
        普通用户只能查看自己的任务
        """
        if self.is_admin or self.is_moderator:
            return True
        return task.user_id == self.id
    
    def to_dict(self):
        """转换为字典格式"""
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'role': self.role,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
    
    def __repr__(self):
        return f'<User {self.username}>'


class Task(db.Model):
    """
    任务模型
    存储转码任务的完整信息
    """
    __tablename__ = 'tasks'
    
    id = db.Column(db.Integer, primary_key=True)
    task_name = db.Column(db.String(200), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    
    # 源文件信息
    source_filename = db.Column(db.String(500), nullable=False)
    source_path = db.Column(db.String(1000), nullable=False)
    source_size = db.Column(db.BigInteger, default=0)  # 字节
    source_duration = db.Column(db.Float, default=0)  # 秒
    
    # 目标文件信息
    target_format = db.Column(db.String(20), nullable=False)
    target_filename = db.Column(db.String(500))
    target_path = db.Column(db.String(1000))
    target_size = db.Column(db.BigInteger, default=0)
    
    # 转码参数
    video_codec = db.Column(db.String(50))
    video_bitrate = db.Column(db.String(20))
    video_resolution = db.Column(db.String(20))  # 如 1920x1080
    video_fps = db.Column(db.Integer)
    video_quality = db.Column(db.Integer)  # CRF值
    
    audio_codec = db.Column(db.String(50))
    audio_bitrate = db.Column(db.String(20))
    audio_channels = db.Column(db.Integer)
    audio_sample_rate = db.Column(db.Integer)
    
    # 任务状态
    status = db.Column(db.String(20), default='pending', index=True)
    progress = db.Column(db.Float, default=0)  # 0-100
    retry_count = db.Column(db.Integer, default=0)
    max_retries = db.Column(db.Integer, default=3)
    
    # 时间信息
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    queued_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    
    # 错误信息
    error_message = db.Column(db.Text)
    
    # 分类归档信息
    archive_category = db.Column(db.String(50))
    is_archived = db.Column(db.Boolean, default=False, index=True)
    
    # 关联关系
    histories = db.relationship('TaskHistory', backref='task', lazy='dynamic', cascade='all, delete-orphan')
    
    def get_status_display(self):
        """获取状态显示名称"""
        from config import Config
        return Config.TASK_STATUS_NAMES.get(self.status, self.status)
    
    def get_file_type(self):
        """获取文件类型（视频/音频）"""
        from config import Config
        ext = self.source_filename.rsplit('.', 1)[1].lower() if '.' in self.source_filename else ''
        if ext in Config.ALLOWED_VIDEO_EXTENSIONS:
            return 'video'
        return 'audio'
    
    def get_duration_display(self):
        """获取时长显示（MM:SS或HH:MM:SS）"""
        if self.source_duration <= 0:
            return '未知'
        hours = int(self.source_duration // 3600)
        minutes = int((self.source_duration % 3600) // 60)
        seconds = int(self.source_duration % 60)
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"
    
    def get_size_display(self, size=None):
        """获取文件大小显示（自动单位转换）"""
        size = size or self.source_size
        if size == 0:
            return '0 B'
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return f"{size:.2f} {unit}"
            size /= 1024.0
        return f"{size:.2f} PB"
    
    def can_retry(self):
        """检查是否可以重试"""
        return (self.status in ['failed', 'cancelled']) and \
               (self.retry_count < self.max_retries)
    
    def to_dict(self, include_details=False):
        """转换为字典格式"""
        result = {
            'id': self.id,
            'task_name': self.task_name,
            'user_id': self.user_id,
            'source_filename': self.source_filename,
            'target_format': self.target_format,
            'status': self.status,
            'status_display': self.get_status_display(),
            'progress': self.progress,
            'retry_count': self.retry_count,
            'max_retries': self.max_retries,
            'source_size': self.source_size,
            'source_size_display': self.get_size_display(),
            'duration_display': self.get_duration_display(),
            'is_archived': self.is_archived,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None
        }
        
        if include_details:
            result.update({
                'source_path': self.source_path,
                'source_duration': self.source_duration,
                'target_filename': self.target_filename,
                'target_path': self.target_path,
                'target_size': self.target_size,
                'video_codec': self.video_codec,
                'video_bitrate': self.video_bitrate,
                'video_resolution': self.video_resolution,
                'video_fps': self.video_fps,
                'video_quality': self.video_quality,
                'audio_codec': self.audio_codec,
                'audio_bitrate': self.audio_bitrate,
                'audio_channels': self.audio_channels,
                'audio_sample_rate': self.audio_sample_rate,
                'queued_at': self.queued_at.isoformat() if self.queued_at else None,
                'error_message': self.error_message,
                'archive_category': self.archive_category
            })
        
        return result
    
    def __repr__(self):
        return f'<Task {self.id} - {self.task_name}>'


class TaskHistory(db.Model):
    """
    任务历史记录模型
    记录任务的操作历史和状态变更
    """
    __tablename__ = 'task_histories'
    
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=False, index=True)
    operator_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    
    # 操作信息
    action = db.Column(db.String(50), nullable=False)  # create, update, cancel, retry, archive, etc.
    old_status = db.Column(db.String(20))
    new_status = db.Column(db.String(20))
    description = db.Column(db.String(500))
    
    # 时间戳
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    
    def get_action_display(self):
        """获取操作显示名称"""
        action_names = {
            'create': '创建任务',
            'update': '更新任务',
            'queue': '加入队列',
            'start': '开始处理',
            'complete': '完成处理',
            'fail': '处理失败',
            'cancel': '取消任务',
            'retry': '重试任务',
            'archive': '归档任务',
            'unarchive': '取消归档',
            'delete': '删除任务'
        }
        return action_names.get(self.action, self.action)
    
    def to_dict(self):
        """转换为字典格式"""
        return {
            'id': self.id,
            'task_id': self.task_id,
            'operator_id': self.operator_id,
            'action': self.action,
            'action_display': self.get_action_display(),
            'old_status': self.old_status,
            'new_status': self.new_status,
            'description': self.description,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    def __repr__(self):
        return f'<TaskHistory {self.id} - {self.action}>'
