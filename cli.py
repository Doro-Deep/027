#!/usr/bin/env python3
"""
视频音频批量转码平台 - 命令行工具
包含数据库迁移、初始化、管理等命令
"""
import os
import sys
import eventlet
eventlet.monkey_patch()

from dotenv import load_dotenv
load_dotenv()

import click
from flask.cli import FlaskGroup

from app import create_app, db, socketio
from models import User


def create_cli_app(info=None):
    """创建应用供Flask CLI使用"""
    config_name = os.getenv('FLASK_ENV', 'development')
    return create_app(config_name)


@click.group(cls=FlaskGroup, create_app=create_cli_app)
def cli():
    """视频音频批量转码平台管理命令"""
    pass


@cli.command('init-db')
@click.option('--drop-existing', is_flag=True, help='删除现有表后重新创建')
def init_db_command(drop_existing):
    """
    初始化数据库（创建所有表）
    注意：这是开发环境快速初始化方式，生产环境请使用 Flask-Migrate
    """
    app = create_cli_app()
    with app.app_context():
        if drop_existing:
            click.confirm('确认要删除所有表？', abort=True)
            db.drop_all()
            click.echo('已删除所有表')
        
        db.create_all()
        click.echo('数据库表创建完成')
        
        # 创建默认用户
        admin = User.query.filter_by(role=3).first()
        if not admin:
            admin = User(
                username='admin',
                email='admin@example.com',
                role=3,
                is_active=True
            )
            admin.set_password('admin123')
            db.session.add(admin)
            
            test_user = User(
                username='user',
                email='user@example.com',
                role=1,
                is_active=True
            )
            test_user.set_password('user123')
            db.session.add(test_user)
            
            db.session.commit()
            click.echo('默认用户已创建:')
            click.echo('  管理员: admin / admin123')
            click.echo('  普通用户: user / user123')
        else:
            click.echo('默认用户已存在')


@cli.command('create-user')
@click.option('--username', prompt=True, help='用户名')
@click.option('--email', prompt=True, help='邮箱地址')
@click.option('--password', prompt=True, hide_input=True, 
              confirmation_prompt=True, help='密码')
@click.option('--role', type=click.Choice(['1', '2', '3']), 
              default='1', help='角色: 1=普通用户, 2=审核员, 3=管理员')
def create_user_command(username, email, password, role):
    """创建新用户"""
    app = create_cli_app()
    with app.app_context():
        # 检查用户名是否存在
        if User.query.filter_by(username=username).first():
            click.echo(f'错误: 用户名 "{username}" 已存在')
            sys.exit(1)
        
        # 检查邮箱是否存在
        if User.query.filter_by(email=email).first():
            click.echo(f'错误: 邮箱 "{email}" 已被注册')
            sys.exit(1)
        
        user = User(
            username=username,
            email=email,
            role=int(role),
            is_active=True
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        role_names = {1: '普通用户', 2: '审核员', 3: '管理员'}
        click.echo(f'用户创建成功: {username} ({role_names[int(role)]})')


@cli.command('list-users')
def list_users_command():
    """列出所有用户"""
    app = create_cli_app()
    with app.app_context():
        users = User.query.order_by(User.id).all()
        role_names = {1: '普通用户', 2: '审核员', 3: '管理员'}
        
        click.echo(f'{"ID":<6} {"用户名":<15} {"邮箱":<30} {"角色":<10} {"状态":<8}')
        click.echo('-' * 70)
        for user in users:
            status = '正常' if user.is_active else '禁用'
            click.echo(f'{user.id:<6} {user.username:<15} {user.email:<30} '
                      f'{role_names.get(user.role, "未知"):<10} {status:<8}')


@cli.command('reset-password')
@click.option('--username', prompt=True, help='用户名')
@click.option('--password', prompt=True, hide_input=True,
              confirmation_prompt=True, help='新密码')
def reset_password_command(username, password):
    """重置用户密码"""
    app = create_cli_app()
    with app.app_context():
        user = User.query.filter_by(username=username).first()
        if not user:
            click.echo(f'错误: 未找到用户 "{username}"')
            sys.exit(1)
        
        user.set_password(password)
        db.session.commit()
        click.echo(f'用户 "{username}" 密码已重置')


@cli.command('toggle-user')
@click.option('--username', prompt=True, help='用户名')
def toggle_user_command(username):
    """切换用户激活状态"""
    app = create_cli_app()
    with app.app_context():
        user = User.query.filter_by(username=username).first()
        if not user:
            click.echo(f'错误: 未找到用户 "{username}"')
            sys.exit(1)
        
        # 不能禁用自己
        if user.username == 'admin':
            click.echo('错误: 不能禁用默认管理员账户')
            sys.exit(1)
        
        user.is_active = not user.is_active
        db.session.commit()
        
        status = '已启用' if user.is_active else '已禁用'
        click.echo(f'用户 "{username}" {status}')


@cli.command('run')
@click.option('--host', default='127.0.0.1', help='监听地址')
@click.option('--port', default=5000, type=int, help='监听端口')
@click.option('--debug/--no-debug', default=True, help='调试模式')
def run_command(host, port, debug):
    """
    启动开发服务器
    """
    app = create_cli_app()
    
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
        print("请确保已安装FFmpeg并添加到系统PATH")
        print()
    
    print("=" * 60)
    print("  服务即将启动...")
    print("=" * 60)
    print()
    print(f"  环境: {os.getenv('FLASK_ENV', 'development')}")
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


if __name__ == '__main__':
    cli()
