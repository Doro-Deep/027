"""
视频音频批量转码平台 - FFmpeg转码核心模块
负责处理音视频文件的转码操作、信息获取和进度监控
"""
import os
import re
import json
import subprocess
import threading
from datetime import datetime
from typing import Optional, Dict, Any, Callable, List, Tuple


class Transcoder:
    """
    转码器类
    封装FFmpeg的所有转码操作
    """
    
    def __init__(self, ffmpeg_path: str = 'ffmpeg', ffprobe_path: str = 'ffprobe'):
        """
        初始化转码器
        :param ffmpeg_path: FFmpeg可执行文件路径
        :param ffprobe_path: FFprobe可执行文件路径
        """
        self.ffmpeg_path = ffmpeg_path
        self.ffprobe_path = ffprobe_path
        self._progress_callbacks: List[Callable] = []
        self._stop_event: Optional[threading.Event] = None
    
    def check_ffmpeg_available(self) -> Tuple[bool, str]:
        """
        检查FFmpeg是否可用
        :return: (是否可用, 版本信息或错误信息)
        """
        try:
            result = subprocess.run(
                [self.ffmpeg_path, '-version'],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                # 解析版本信息
                match = re.search(r'ffmpeg version (\S+)', result.stdout)
                version = match.group(1) if match else '未知版本'
                return True, f"FFmpeg {version} 可用"
            return False, f"FFmpeg执行错误: {result.stderr}"
        except FileNotFoundError:
            return False, f"未找到FFmpeg，请确保已安装并配置正确路径"
        except Exception as e:
            return False, f"检查FFmpeg时发生错误: {str(e)}"
    
    def get_media_info(self, file_path: str) -> Dict[str, Any]:
        """
        使用FFprobe获取媒体文件信息
        :param file_path: 媒体文件路径
        :return: 媒体信息字典
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        try:
            # 使用ffprobe获取JSON格式信息
            cmd = [
                self.ffprobe_path,
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                '-hide_banner',
                file_path
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode != 0:
                raise RuntimeError(f"FFprobe执行失败: {result.stderr}")
            
            info = json.loads(result.stdout)
            return self._parse_media_info(info)
            
        except json.JSONDecodeError:
            raise RuntimeError(f"无法解析FFprobe输出")
        except Exception as e:
            raise RuntimeError(f"获取媒体信息失败: {str(e)}")
    
    def _parse_media_info(self, raw_info: Dict[str, Any]) -> Dict[str, Any]:
        """
        解析原始FFprobe输出为结构化信息
        :param raw_info: FFprobe输出的JSON字典
        :return: 解析后的媒体信息
        """
        format_info = raw_info.get('format', {})
        streams = raw_info.get('streams', [])
        
        result = {
            'filename': format_info.get('filename', ''),
            'size': int(format_info.get('size', 0)),
            'duration': float(format_info.get('duration', 0)),
            'bitrate': int(format_info.get('bit_rate', 0)) if format_info.get('bit_rate') else 0,
            'format_name': format_info.get('format_name', ''),
            'format_long_name': format_info.get('format_long_name', ''),
            'streams': [],
            'video_streams': [],
            'audio_streams': [],
            'subtitle_streams': []
        }
        
        # 解析各个流
        for stream in streams:
            stream_type = stream.get('codec_type', 'unknown')
            stream_info = {
                'index': stream.get('index', 0),
                'codec_type': stream_type,
                'codec_name': stream.get('codec_name', ''),
                'codec_long_name': stream.get('codec_long_name', ''),
                'duration': float(stream.get('duration', 0)) if stream.get('duration') else 0
            }
            
            # 视频流额外信息
            if stream_type == 'video':
                stream_info.update({
                    'width': stream.get('width', 0),
                    'height': stream.get('height', 0),
                    'coded_width': stream.get('coded_width', 0),
                    'coded_height': stream.get('coded_height', 0),
                    'aspect_ratio': stream.get('display_aspect_ratio', ''),
                    'frame_rate': self._parse_frame_rate(stream.get('r_frame_rate', '0/1')),
                    'pix_fmt': stream.get('pix_fmt', ''),
                    'bitrate': int(stream.get('bit_rate', 0)) if stream.get('bit_rate') else 0
                })
                result['video_streams'].append(stream_info)
            
            # 音频流额外信息
            elif stream_type == 'audio':
                stream_info.update({
                    'channels': stream.get('channels', 0),
                    'channel_layout': stream.get('channel_layout', ''),
                    'sample_rate': int(stream.get('sample_rate', 0)) if stream.get('sample_rate') else 0,
                    'bitrate': int(stream.get('bit_rate', 0)) if stream.get('bit_rate') else 0
                })
                result['audio_streams'].append(stream_info)
            
            # 字幕流
            elif stream_type == 'subtitle':
                result['subtitle_streams'].append(stream_info)
            
            result['streams'].append(stream_info)
        
        # 计算整体信息
        result['has_video'] = len(result['video_streams']) > 0
        result['has_audio'] = len(result['audio_streams']) > 0
        result['media_type'] = 'video' if result['has_video'] else 'audio'
        
        # 使用第一个视频流的分辨率
        if result['video_streams']:
            result['width'] = result['video_streams'][0]['width']
            result['height'] = result['video_streams'][0]['height']
            result['resolution'] = f"{result['width']}x{result['height']}"
            result['frame_rate'] = result['video_streams'][0]['frame_rate']
        
        return result
    
    def _parse_frame_rate(self, frame_rate_str: str) -> float:
        """
        解析帧率字符串（如 "30/1" 或 "2997/100"）
        :param frame_rate_str: 帧率字符串
        :return: 浮点数值
        """
        if not frame_rate_str or frame_rate_str == '0/0':
            return 0.0
        try:
            if '/' in frame_rate_str:
                num, den = map(float, frame_rate_str.split('/'))
                if den == 0:
                    return 0.0
                return num / den
            return float(frame_rate_str)
        except (ValueError, ZeroDivisionError):
            return 0.0
    
    def transcode(
        self,
        source_path: str,
        target_path: str,
        params: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Callable] = None,
        stop_event: Optional[threading.Event] = None
    ) -> Dict[str, Any]:
        """
        执行转码操作
        :param source_path: 源文件路径
        :param target_path: 目标文件路径
        :param params: 转码参数字典
        :param progress_callback: 进度回调函数，接收参数: (进度百分比, 已处理时间, 速度)
        :param stop_event: 用于停止转码的事件对象
        :return: 转码结果字典
        """
        params = params or {}
        self._stop_event = stop_event
        
        # 确保目标目录存在
        target_dir = os.path.dirname(target_path)
        if target_dir and not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)
        
        # 构建FFmpeg命令
        cmd = self._build_ffmpeg_command(source_path, target_path, params)
        
        # 获取源文件时长用于进度计算
        try:
            source_info = self.get_media_info(source_path)
            total_duration = source_info['duration']
        except Exception:
            total_duration = 0
        
        result = {
            'success': False,
            'source_path': source_path,
            'target_path': target_path,
            'command': ' '.join(cmd),
            'start_time': datetime.now(),
            'end_time': None,
            'duration_seconds': 0,
            'error': None,
            'progress': 0.0,
            'output_size': 0
        }
        
        try:
            # 使用Popen执行命令以获取实时输出
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            # 实时解析输出
            for line in process.stdout:
                # 检查是否需要停止
                if stop_event and stop_event.is_set():
                    process.terminate()
                    result['error'] = '转码已被用户取消'
                    return result
                
                # 解析进度信息
                progress_data = self._parse_ffmpeg_output(line, total_duration)
                if progress_data:
                    result['progress'] = progress_data.get('percent', 0)
                    if progress_callback:
                        progress_callback(
                            progress_data.get('percent', 0),
                            progress_data.get('time', 0),
                            progress_data.get('speed', 0)
                        )
            
            # 等待进程结束
            process.wait()
            
            # 检查执行结果
            if process.returncode == 0:
                result['success'] = True
                result['progress'] = 100.0
                if os.path.exists(target_path):
                    result['output_size'] = os.path.getsize(target_path)
            else:
                # 获取错误信息
                error_output = ''
                # 这里我们需要重新运行以获取错误信息，或者使用communicate
                # 简化处理：设置通用错误
                result['error'] = f'FFmpeg执行失败，返回码: {process.returncode}'
                
        except subprocess.TimeoutExpired:
            result['error'] = '转码超时'
        except FileNotFoundError:
            result['error'] = '未找到FFmpeg可执行文件'
        except Exception as e:
            result['error'] = f'转码过程中发生错误: {str(e)}'
        finally:
            result['end_time'] = datetime.now()
            result['duration_seconds'] = (result['end_time'] - result['start_time']).total_seconds()
        
        return result
    
    def _build_ffmpeg_command(
        self,
        source_path: str,
        target_path: str,
        params: Dict[str, Any]
    ) -> List[str]:
        """
        构建FFmpeg命令
        :param source_path: 源文件路径
        :param target_path: 目标文件路径
        :param params: 转码参数
        :return: 命令参数列表
        """
        cmd = [self.ffmpeg_path, '-y', '-i', source_path]
        
        # 视频参数
        if params.get('video_codec'):
            cmd.extend(['-c:v', params['video_codec']])
            
            # CRF质量参数（用于H.264/H.265等）
            if params.get('video_quality') is not None:
                cmd.extend(['-crf', str(params['video_quality'])])
            
            # 视频比特率
            if params.get('video_bitrate'):
                cmd.extend(['-b:v', params['video_bitrate']])
            
            # 分辨率
            if params.get('video_resolution'):
                cmd.extend(['-vf', f'scale={params["video_resolution"]}'])
            
            # 帧率
            if params.get('video_fps'):
                cmd.extend(['-r', str(params['video_fps'])])
        
        # 音频参数
        if params.get('audio_codec'):
            cmd.extend(['-c:a', params['audio_codec']])
            
            # 音频比特率
            if params.get('audio_bitrate'):
                cmd.extend(['-b:a', params['audio_bitrate']])
            
            # 声道数
            if params.get('audio_channels'):
                cmd.extend(['-ac', str(params['audio_channels'])])
            
            # 采样率
            if params.get('audio_sample_rate'):
                cmd.extend(['-ar', str(params['audio_sample_rate'])])
        
        # 多线程
        if params.get('threads'):
            cmd.extend(['-threads', str(params['threads'])])
        
        # 强制覆盖
        cmd.append('-y')
        
        # 输出文件
        cmd.append(target_path)
        
        return cmd
    
    def _parse_ffmpeg_output(self, line: str, total_duration: float) -> Optional[Dict[str, Any]]:
        """
        解析FFmpeg输出行，提取进度信息
        :param line: FFmpeg输出行
        :param total_duration: 总时长（秒）
        :return: 进度信息字典或None
        """
        # 匹配类似: frame=  100 fps= 25 q=-1.0 size=  1000kB time=00:00:04.00 bitrate=2000.0kbits/s speed=1.0x
        time_pattern = r'time=(\d{2}):(\d{2}):(\d{2})\.(\d{2})'
        time_match = re.search(time_pattern, line)
        
        if not time_match:
            return None
        
        # 解析时间
        hours = int(time_match.group(1))
        minutes = int(time_match.group(2))
        seconds = int(time_match.group(3))
        centiseconds = int(time_match.group(4))
        current_time = hours * 3600 + minutes * 60 + seconds + centiseconds / 100
        
        # 计算百分比
        percent = 0.0
        if total_duration > 0:
            percent = min(100.0, (current_time / total_duration) * 100)
        
        # 解析速度
        speed_pattern = r'speed=([\d.]+)x'
        speed_match = re.search(speed_pattern, line)
        speed = float(speed_match.group(1)) if speed_match else 0.0
        
        return {
            'percent': round(percent, 2),
            'time': current_time,
            'speed': speed
        }
    
    def stop(self):
        """
        停止当前转码
        """
        if self._stop_event:
            self._stop_event.set()
    
    @staticmethod
    def get_supported_formats() -> Dict[str, List[str]]:
        """
        获取支持的格式列表
        :return: 字典，包含视频和音频格式
        """
        return {
            'video': [
                'mp4', 'avi', 'mkv', 'mov', 'wmv', 'flv', 'webm', 'm4v',
                'mpeg', 'mpg', 'ts', 'm2ts', '3gp', 'ogg', 'ogv'
            ],
            'audio': [
                'mp3', 'wav', 'flac', 'aac', 'ogg', 'wma', 'm4a',
                'opus', 'alac', 'ape', 'wv', 'mka', 'ac3'
            ]
        }
    
    @staticmethod
    def get_supported_video_codecs() -> List[str]:
        """
        获取支持的视频编码器列表
        """
        return [
            'libx264', 'libx265', 'libvpx', 'libvpx-vp9',
            'libaom-av1', 'mpeg4', 'wmv2', 'flv',
            'h264_nvenc', 'hevc_nvenc', 'h264_qsv', 'hevc_qsv'
        ]
    
    @staticmethod
    def get_supported_audio_codecs() -> List[str]:
        """
        获取支持的音频编码器列表
        """
        return [
            'aac', 'libmp3lame', 'libopus', 'libvorbis',
            'flac', 'alac', 'pcm_s16le', 'pcm_s24le',
            'ac3', 'eac3', 'dts', 'wma'
        ]
