"""
视频音频批量转码平台 - 任务管理器
负责管理任务队列、调度执行、进度监控和状态更新
"""
import os
import shutil
import threading
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List, Callable, TYPE_CHECKING
from queue import Queue, Empty
from concurrent.futures import ThreadPoolExecutor, Future

from flask import Flask

from app import db
from app.core.transcoder import Transcoder
from config import Config

if TYPE_CHECKING:
    from models import Task, TaskHistory


def _get_task_model():
    """延迟导入Task模型"""
    from models import Task
    return Task


def _get_task_history_model():
    """延迟导入TaskHistory模型"""
    from models import TaskHistory
    return TaskHistory


class TaskManager:
    """
    任务管理器类
    管理任务队列、调度和执行
    """
    
    def __init__(self, app: Flask, socketio=None):
        """
        初始化任务管理器
        :param app: Flask应用实例
        :param socketio: SocketIO实例（可选）
        """
        self.app = app
        self.socketio = socketio
        
        # 配置
        self.max_concurrent_tasks = app.config.get('MAX_CONCURRENT_TASKS', 2)
        self.max_retries = app.config.get('TASK_RETRY_MAX', 3)
        self.task_timeout = app.config.get('TASK_TIMEOUT', 7200)
        
        # 任务队列
        self.task_queue: Queue = Queue()
        
        # 执行器
        self.executor = ThreadPoolExecutor(max_workers=self.max_concurrent_tasks)
        
        # 运行中的任务追踪
        self.running_tasks: Dict[int, Dict[str, Any]] = {}
        self.running_tasks_lock = threading.Lock()
        
        # 转码器
        self.transcoder = Transcoder(
            ffmpeg_path=app.config.get('FFMPEG_PATH', 'ffmpeg'),
            ffprobe_path=app.config.get('FFPROBE_PATH', 'ffprobe')
        )
        
        # 事件标志
        self.shutdown_event = threading.Event()
        
        # 配置日志
        self._setup_logger()
        
        # 启动任务调度线程
        self._start_scheduler()
        
        # 恢复未完成的任务
        self._restore_pending_tasks()
    
    def _setup_logger(self):
        """设置日志记录器"""
        self.logger = logging.getLogger('TaskManager')
        self.logger.setLevel(logging.INFO)
        
        # 创建日志目录
        log_dir = self.app.config.get('LOGS_FOLDER', 'logs')
        if not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)
        
        # 文件处理器
        fh = logging.FileHandler(os.path.join(log_dir, 'tasks.log'), encoding='utf-8')
        fh.setLevel(logging.INFO)
        
        # 格式
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        fh.setFormatter(formatter)
        
        self.logger.addHandler(fh)
    
    def _start_scheduler(self):
        """启动任务调度器线程"""
        scheduler_thread = threading.Thread(
            target=self._scheduler_loop,
            name='TaskScheduler',
            daemon=True
        )
        scheduler_thread.start()
        self.logger.info("任务调度器已启动")
    
    def _scheduler_loop(self):
        """调度器主循环"""
        while not self.shutdown_event.is_set():
            try:
                # 检查是否有空闲工作线程
                with self.running_tasks_lock:
                    running_count = len(self.running_tasks)
                
                if running_count < self.max_concurrent_tasks:
                    # 尝试获取任务
                    try:
                        task_id = self.task_queue.get(timeout=1)
                        self._execute_task(task_id)
                    except Empty:
                        pass
                else:
                    # 等待一下再检查
                    threading.Event().wait(2)
                    
            except Exception as e:
                self.logger.error(f"调度器循环错误: {str(e)}")
                threading.Event().wait(5)
    
    def _restore_pending_tasks(self):
        """恢复启动时未完成的任务"""
        Task = _get_task_model()
        with self.app.app_context():
            # 查找状态为queued或processing的任务
            pending_tasks = Task.query.filter(
                Task.status.in_([
                    Config.TASK_STATUS_QUEUED,
                    Config.TASK_STATUS_PROCESSING
                ])
            ).all()
            
            for task in pending_tasks:
                # 将状态重置为queued
                task.status = Config.TASK_STATUS_QUEUED
                db.session.commit()
                
                # 添加到队列
                self.task_queue.put(task.id)
                self.logger.info(f"恢复任务: {task.id} - {task.task_name}")
            
            if pending_tasks:
                self.logger.info(f"已恢复 {len(pending_tasks)} 个待处理任务")
    
    def submit_task(self, task: Task) -> bool:
        """
        提交任务到队列
        :param task: 任务对象
        :return: 是否成功
        """
        try:
            with self.app.app_context():
                # 更新任务状态
                task.status = Config.TASK_STATUS_QUEUED
                task.queued_at = datetime.utcnow()
                db.session.commit()
                
                # 记录历史
                self._add_history(
                    task.id,
                    action='queue',
                    old_status=Config.TASK_STATUS_PENDING,
                    new_status=Config.TASK_STATUS_QUEUED,
                    description='任务已加入队列'
                )
            
            # 添加到队列
            self.task_queue.put(task.id)
            self.logger.info(f"任务已提交: {task.id} - {task.task_name}")
            
            # 发送SocketIO通知
            self._emit_task_update(task.id, 'queued')
            
            return True
            
        except Exception as e:
            self.logger.error(f"提交任务失败: {str(e)}")
            return False
    
    def _execute_task(self, task_id: int):
        """
        执行任务
        :param task_id: 任务ID
        """
        # 提交到线程池执行
        future = self.executor.submit(self._task_worker, task_id)
        
        # 追踪运行中的任务
        with self.running_tasks_lock:
            self.running_tasks[task_id] = {
                'future': future,
                'start_time': datetime.utcnow(),
                'stop_event': threading.Event()
            }
    
    def _task_worker(self, task_id: int):
        """
        任务工作线程
        :param task_id: 任务ID
        """
        Task = _get_task_model()
        with self.app.app_context():
            task = Task.query.get(task_id)
            if not task:
                self.logger.error(f"任务不存在: {task_id}")
                return
            
            try:
                # 更新状态为处理中
                task.status = Config.TASK_STATUS_PROCESSING
                task.started_at = datetime.utcnow()
                task.progress = 0
                db.session.commit()
                
                # 记录历史
                self._add_history(
                    task.id,
                    action='start',
                    old_status=Config.TASK_STATUS_QUEUED,
                    new_status=Config.TASK_STATUS_PROCESSING,
                    description='开始处理任务'
                )
                
                self._emit_task_update(task.id, 'processing')
                self.logger.info(f"开始处理任务: {task.id}")
                
                # 构建转码参数
                params = self._build_transcode_params(task)
                
                # 获取停止事件
                with self.running_tasks_lock:
                    stop_event = self.running_tasks[task.id]['stop_event']
                
                # 执行转码
                result = self.transcoder.transcode(
                    source_path=task.source_path,
                    target_path=task.target_path or self._generate_target_path(task),
                    params=params,
                    progress_callback=lambda progress, time, speed: self._on_progress(
                        task.id, progress, time, speed
                    ),
                    stop_event=stop_event
                )
                
                # 处理结果
                if result['success']:
                    self._handle_success(task, result)
                else:
                    self._handle_failure(task, result)
                    
            except Exception as e:
                self.logger.error(f"任务执行错误 {task.id}: {str(e)}")
                self._handle_failure(task, {'error': str(e)})
            finally:
                # 从运行中任务移除
                with self.running_tasks_lock:
                    if task.id in self.running_tasks:
                        del self.running_tasks[task.id]
    
    def _build_transcode_params(self, task: Task) -> Dict[str, Any]:
        """
        构建转码参数
        :param task: 任务对象
        :return: 参数字典
        """
        params = {}
        
        # 视频参数
        if task.video_codec:
            params['video_codec'] = task.video_codec
            if task.video_quality is not None:
                params['video_quality'] = task.video_quality
            if task.video_bitrate:
                params['video_bitrate'] = task.video_bitrate
            if task.video_resolution:
                params['video_resolution'] = task.video_resolution
            if task.video_fps:
                params['video_fps'] = task.video_fps
        
        # 音频参数
        if task.audio_codec:
            params['audio_codec'] = task.audio_codec
            if task.audio_bitrate:
                params['audio_bitrate'] = task.audio_bitrate
            if task.audio_channels:
                params['audio_channels'] = task.audio_channels
            if task.audio_sample_rate:
                params['audio_sample_rate'] = task.audio_sample_rate
        
        # 线程数
        params['threads'] = self.app.config.get('DEFAULT_THREADS', 2)
        
        return params
    
    def _generate_target_path(self, task: Task) -> str:
        """
        生成目标文件路径
        :param task: 任务对象
        :return: 目标路径
        """
        output_dir = self.app.config.get('OUTPUT_FOLDER', 'output')
        base_name = os.path.splitext(task.source_filename)[0]
        target_filename = f"{base_name}.{task.target_format}"
        
        # 确保文件名唯一
        counter = 1
        final_filename = target_filename
        while os.path.exists(os.path.join(output_dir, final_filename)):
            final_filename = f"{base_name}_{counter}.{task.target_format}"
            counter += 1
        
        return os.path.join(output_dir, final_filename)
    
    def _on_progress(self, task_id: int, progress: float, time_elapsed: float, speed: float):
        """
        进度更新回调
        :param task_id: 任务ID
        :param progress: 进度百分比
        :param time_elapsed: 已处理时间
        :param speed: 处理速度
        """
        with self.app.app_context():
            task = Task.query.get(task_id)
            if task:
                task.progress = progress
                db.session.commit()
                
                # 发送进度更新
                self._emit_progress_update(task_id, progress, time_elapsed, speed)
    
    def _handle_success(self, task: Task, result: Dict[str, Any]):
        """
        处理成功结果
        :param task: 任务对象
        :param result: 转码结果
        """
        # 更新任务状态
        task.status = Config.TASK_STATUS_COMPLETED
        task.completed_at = datetime.utcnow()
        task.progress = 100
        task.target_path = result['target_path']
        task.target_filename = os.path.basename(result['target_path'])
        task.target_size = result['output_size']
        db.session.commit()
        
        # 记录历史
        self._add_history(
            task.id,
            action='complete',
            old_status=Config.TASK_STATUS_PROCESSING,
            new_status=Config.TASK_STATUS_COMPLETED,
            description=f'转码完成，输出文件: {task.target_filename}'
        )
        
        self._emit_task_update(task.id, 'completed')
        self.logger.info(f"任务完成: {task.id}")
    
    def _handle_failure(self, task: Task, result: Dict[str, Any]):
        """
        处理失败结果
        :param task: 任务对象
        :param result: 转码结果
        """
        error_message = result.get('error', '未知错误')
        
        # 检查是否可以重试
        if task.retry_count < self.max_retries:
            task.retry_count += 1
            task.status = Config.TASK_STATUS_RETRYING
            db.session.commit()
            
            self._add_history(
                task.id,
                action='retry',
                old_status=Config.TASK_STATUS_PROCESSING,
                new_status=Config.TASK_STATUS_RETRYING,
                description=f'转码失败，准备重试 ({task.retry_count}/{self.max_retries})，错误: {error_message}'
            )
            
            self.logger.warning(f"任务失败，准备重试 {task.id}: {error_message}")
            
            # 延迟后重新加入队列
            def requeue():
                threading.Event().wait(3)
                self.task_queue.put(task.id)
            
            threading.Thread(target=requeue, daemon=True).start()
        else:
            # 重试次数用尽
            task.status = Config.TASK_STATUS_FAILED
            task.error_message = error_message
            db.session.commit()
            
            self._add_history(
                task.id,
                action='fail',
                old_status=Config.TASK_STATUS_PROCESSING,
                new_status=Config.TASK_STATUS_FAILED,
                description=f'转码失败，已重试 {self.max_retries} 次，错误: {error_message}'
            )
            
            self._emit_task_update(task.id, 'failed')
            self.logger.error(f"任务失败 {task.id}: {error_message}")
    
    def cancel_task(self, task_id: int, user_id: int = None) -> bool:
        """
        取消任务
        :param task_id: 任务ID
        :param user_id: 操作者用户ID
        :return: 是否成功
        """
        with self.app.app_context():
            task = Task.query.get(task_id)
            if not task:
                return False
            
            # 只能取消队列中或处理中的任务
            if task.status not in [
                Config.TASK_STATUS_QUEUED,
                Config.TASK_STATUS_PROCESSING,
                Config.TASK_STATUS_RETRYING
            ]:
                return False
            
            old_status = task.status
            task.status = Config.TASK_STATUS_CANCELLED
            db.session.commit()
            
            # 记录历史
            self._add_history(
                task.id,
                action='cancel',
                old_status=old_status,
                new_status=Config.TASK_STATUS_CANCELLED,
                description='用户取消了任务',
                operator_id=user_id
            )
            
            # 发送停止信号（如果正在运行）
            with self.running_tasks_lock:
                if task_id in self.running_tasks:
                    self.running_tasks[task_id]['stop_event'].set()
            
            self._emit_task_update(task.id, 'cancelled')
            self.logger.info(f"任务已取消: {task_id}")
            
            return True
    
    def retry_task(self, task_id: int, user_id: int = None) -> bool:
        """
        重试失败的任务
        :param task_id: 任务ID
        :param user_id: 操作者用户ID
        :return: 是否成功
        """
        with self.app.app_context():
            task = Task.query.get(task_id)
            if not task:
                return False
            
            # 只能重试失败或已取消的任务
            if task.status not in [
                Config.TASK_STATUS_FAILED,
                Config.TASK_STATUS_CANCELLED
            ]:
                return False
            
            old_status = task.status
            task.status = Config.TASK_STATUS_QUEUED
            task.queued_at = datetime.utcnow()
            task.retry_count = 0
            task.progress = 0
            task.error_message = None
            db.session.commit()
            
            # 记录历史
            self._add_history(
                task.id,
                action='retry',
                old_status=old_status,
                new_status=Config.TASK_STATUS_QUEUED,
                description='用户手动重试任务',
                operator_id=user_id
            )
            
            # 添加到队列
            self.task_queue.put(task.id)
            self._emit_task_update(task.id, 'queued')
            self.logger.info(f"任务已重试: {task_id}")
            
            return True
    
    def archive_task(self, task_id: int, category: str = None, user_id: int = None) -> bool:
        """
        归档任务
        :param task_id: 任务ID
        :param category: 归档分类
        :param user_id: 操作者用户ID
        :return: 是否成功
        """
        with self.app.app_context():
            task = Task.query.get(task_id)
            if not task:
                return False
            
            # 只能归档已完成或失败的任务
            if task.status not in [
                Config.TASK_STATUS_COMPLETED,
                Config.TASK_STATUS_FAILED,
                Config.TASK_STATUS_CANCELLED
            ]:
                return False
            
            old_status = task.status
            task.is_archived = True
            task.archive_category = category or '默认分类'
            db.session.commit()
            
            # 记录历史
            self._add_history(
                task.id,
                action='archive',
                old_status=old_status,
                new_status=Config.TASK_STATUS_ARCHIVED,
                description=f'任务已归档，分类: {task.archive_category}',
                operator_id=user_id
            )
            
            # 如果目标文件存在，移动到归档目录
            if task.target_path and os.path.exists(task.target_path):
                archive_dir = self.app.config.get('ARCHIVE_FOLDER', 'archive')
                category_dir = os.path.join(archive_dir, task.archive_category)
                os.makedirs(category_dir, exist_ok=True)
                
                try:
                    new_path = os.path.join(category_dir, os.path.basename(task.target_path))
                    shutil.move(task.target_path, new_path)
                    task.target_path = new_path
                    db.session.commit()
                except Exception as e:
                    self.logger.error(f"移动归档文件失败: {str(e)}")
            
            self._emit_task_update(task.id, 'archived')
            self.logger.info(f"任务已归档: {task_id}")
            
            return True
    
    def get_task_status(self, task_id: int) -> Optional[Dict[str, Any]]:
        """
        获取任务状态
        :param task_id: 任务ID
        :return: 状态信息
        """
        Task = _get_task_model()
        with self.app.app_context():
            task = Task.query.get(task_id)
            if not task:
                return None
            
            return {
                'id': task.id,
                'status': task.status,
                'status_display': task.get_status_display(),
                'progress': task.progress,
                'retry_count': task.retry_count,
                'error_message': task.error_message,
                'created_at': task.created_at.isoformat() if task.created_at else None,
                'started_at': task.started_at.isoformat() if task.started_at else None,
                'completed_at': task.completed_at.isoformat() if task.completed_at else None
            }
    
    def _add_history(
        self,
        task_id: int,
        action: str,
        old_status: str = None,
        new_status: str = None,
        description: str = None,
        operator_id: int = None
    ):
        """
        添加任务历史记录
        """
        TaskHistory = _get_task_history_model()
        history = TaskHistory(
            task_id=task_id,
            operator_id=operator_id,
            action=action,
            old_status=old_status,
            new_status=new_status,
            description=description
        )
        db.session.add(history)
        db.session.commit()
    
    def _emit_task_update(self, task_id: int, event: str):
        """
        发送任务更新SocketIO事件
        """
        if self.socketio:
            Task = _get_task_model()
            with self.app.app_context():
                task = Task.query.get(task_id)
                if task:
                    self.socketio.emit(
                        'task_update',
                        {'task_id': task_id, 'task': task.to_dict()},
                        namespace='/tasks'
                    )
    
    def _emit_progress_update(self, task_id: int, progress: float, time_elapsed: float, speed: float):
        """
        发送进度更新SocketIO事件
        """
        if self.socketio:
            self.socketio.emit(
                'progress_update',
                {
                    'task_id': task_id,
                    'progress': progress,
                    'time_elapsed': time_elapsed,
                    'speed': speed
                },
                namespace='/tasks'
            )
    
    def shutdown(self, wait: bool = True):
        """
        关闭任务管理器
        :param wait: 是否等待当前任务完成
        """
        self.shutdown_event.set()
        
        if wait:
            with self.running_tasks_lock:
                for task_id, info in self.running_tasks.items():
                    self.logger.info(f"等待任务完成: {task_id}")
                    try:
                        info['future'].result(timeout=300)
                    except Exception:
                        pass
        
        self.executor.shutdown(wait=wait)
        self.logger.info("任务管理器已关闭")
