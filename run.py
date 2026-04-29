#!/usr/bin/env python3
"""
视频音频批量转码平台 - 主入口文件
运行此文件启动Web服务
"""
import os
import sys
import eventlet
eventlet.monkey_patch()

from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

from app import create_app, socketio

# 获取配置
config_name = os.getenv('FLASK_ENV', 'development')

# 创建应用
app = create_app(config_name)

if __name__ == '__main__':
    print("=" * 60)
    print("  视频音频批量转码平台")
    print("  Video/Audio Batch Transcoding Platform")
    print("=" * 60)
    print()
    
    # 检查FFmpeg
    from app.core.transcoder import Transcoder
    transcoder = Transcoder(
        app.config.get('FFMPEG_PATH', 'ffmpeg'),
        app.config.get('FFPROBE_PATH', 'ffprobe')
    )
    
    available, message = transcoder.check_ffmpeg_available()
    print(f"[系统检查] FFmpeg: {message}")
    print()
    
    if not available:
        print("=" * 60)
        print(" 警告: FFmpeg 未安装或未正确配置")
        print("=" * 60)
        print()
        print("请确保已安装FFmpeg并添加到系统PATH，或在 .env 文件中配置:")
        print("  FFMPEG_PATH=/path/to/ffmpeg")
        print("  FFPROBE_PATH=/path/to/ffprobe")
        print()
        print("Windows 安装方式:")
        print("  1. 下载 FFmpeg: https://www.gyan.dev/ffmpeg/builds/")
        print("  2. 解压并将 bin 目录添加到系统 PATH")
        print()
        print("或使用 winget 安装:")
        print("  winget install ffmpeg")
        print()
    
    # 获取服务器配置
    host = os.getenv('FLASK_HOST', '127.0.0.1')
    port = int(os.getenv('FLASK_PORT', 5000))
    debug = os.getenv('FLASK_DEBUG', 'true').lower() == 'true'
    
    print("=" * 60)
    print("  服务即将启动...")
    print("=" * 60)
    print()
    print(f"  环境: {config_name}")
    print(f"  地址: http://{host}:{port}")
    print(f"  调试模式: {'开启' if debug else '关闭'}")
    print()
    print("  默认账户:")
    print("    管理员: admin / admin123")
    print("    普通用户: user / user123")
    print()
    print("=" * 60)
    print("  按 Ctrl+C 停止服务")
    print("=" * 60)
    print()
    
    # 启动服务
    try:
        socketio.run(
            app,
            host=host,
            port=port,
            debug=debug,
            allow_unsafe_werkzeug=True
        )
    except KeyboardInterrupt:
        print("\n\n服务已停止")
        sys.exit(0)
