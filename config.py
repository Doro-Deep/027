"""
视频音频批量转码平台 - 配置文件
"""
import os

# 项目基础路径
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    """基础配置类"""
    
    # Flask密钥
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'transcoder-platform-secret-key-2024'
    
    # 数据库配置
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'transcoder.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = False  # 是否打印SQL语句
    
    # 文件上传配置
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
    OUTPUT_FOLDER = os.path.join(BASE_DIR, 'output')
    ARCHIVE_FOLDER = os.path.join(BASE_DIR, 'archive')
    LOGS_FOLDER = os.path.join(BASE_DIR, 'logs')
    
    # 允许的文件类型
    ALLOWED_VIDEO_EXTENSIONS = {'mp4', 'avi', 'mkv', 'mov', 'wmv', 'flv', 'webm', 'm4v'}
    ALLOWED_AUDIO_EXTENSIONS = {'mp3', 'wav', 'flac', 'aac', 'ogg', 'wma', 'm4a'}
    ALLOWED_EXTENSIONS = ALLOWED_VIDEO_EXTENSIONS | ALLOWED_AUDIO_EXTENSIONS
    
    # 最大上传文件大小 (1GB)
    MAX_CONTENT_LENGTH = 1024 * 1024 * 1024
    
    # FFmpeg配置
    FFMPEG_PATH = os.environ.get('FFMPEG_PATH') or 'ffmpeg'
    FFPROBE_PATH = os.environ.get('FFPROBE_PATH') or 'ffprobe'
    
    # 转码配置
    DEFAULT_VIDEO_CODEC = 'libx264'
    DEFAULT_AUDIO_CODEC = 'aac'
    DEFAULT_VIDEO_QUALITY = 23  # CRF值，越低质量越高
    DEFAULT_AUDIO_QUALITY = 192  # 音频比特率 kbps
    DEFAULT_THREADS = 2  # 转码使用的线程数
    
    # 任务队列配置
    MAX_CONCURRENT_TASKS = 2  # 最大并发任务数
    TASK_RETRY_MAX = 3  # 最大重试次数
    TASK_TIMEOUT = 7200  # 任务超时时间（秒）
    
    # 用户角色定义
    ROLE_USER = 1
    ROLE_MODERATOR = 2
    ROLE_ADMIN = 3
    
    ROLE_NAMES = {
        ROLE_USER: '普通用户',
        ROLE_MODERATOR: '审核员',
        ROLE_ADMIN: '管理员'
    }
    
    # 任务状态定义
    TASK_STATUS_PENDING = 'pending'
    TASK_STATUS_QUEUED = 'queued'
    TASK_STATUS_PROCESSING = 'processing'
    TASK_STATUS_COMPLETED = 'completed'
    TASK_STATUS_FAILED = 'failed'
    TASK_STATUS_RETRYING = 'retrying'
    TASK_STATUS_CANCELLED = 'cancelled'
    TASK_STATUS_ARCHIVED = 'archived'
    
    TASK_STATUS_NAMES = {
        TASK_STATUS_PENDING: '待处理',
        TASK_STATUS_QUEUED: '队列中',
        TASK_STATUS_PROCESSING: '处理中',
        TASK_STATUS_COMPLETED: '已完成',
        TASK_STATUS_FAILED: '失败',
        TASK_STATUS_RETRYING: '重试中',
        TASK_STATUS_CANCELLED: '已取消',
        TASK_STATUS_ARCHIVED: '已归档'
    }
    
    # SocketIO配置
    SOCKETIO_ASYNC_MODE = 'eventlet'
    SOCKETIO_CORS_ALLOWED_ORIGINS = "*"
    
    @staticmethod
    def init_app(app):
        """初始化应用"""
        # 确保必需的目录存在
        directories = [
            app.config['UPLOAD_FOLDER'],
            app.config['OUTPUT_FOLDER'],
            app.config['ARCHIVE_FOLDER'],
            app.config['LOGS_FOLDER'],
            os.path.join(BASE_DIR, 'instance')
        ]
        for directory in directories:
            if not os.path.exists(directory):
                os.makedirs(directory, exist_ok=True)


class DevelopmentConfig(Config):
    """开发环境配置"""
    DEBUG = True
    SQLALCHEMY_ECHO = False  # 生产环境关闭SQL日志


class TestingConfig(Config):
    """测试环境配置"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'


class ProductionConfig(Config):
    """生产环境配置"""
    DEBUG = False
    TESTING = False


# 配置字典
config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
