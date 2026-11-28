import argparse
import hashlib
import json
import logging
import os
import socket
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from waitress import create_server

from .app import create_app


def address_url(host, port):
    browser_host = {'0.0.0.0': '127.0.0.1', '::': '::1'}.get(host, host)
    if ':' in browser_host:
        browser_host = f'[{browser_host}]'
    return f'http://{browser_host}:{port}'


def bind_socket(host, port):
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    listener = socket.socket(family, socket.SOCK_STREAM)
    try:
        option = socket.SO_EXCLUSIVEADDRUSE if sys.platform == 'win32' else socket.SO_REUSEADDR
        listener.setsockopt(socket.SOL_SOCKET, option, 1)
        listener.bind((host, port))
    except OSError:
        listener.close()
        raise
    return listener


def existing_instance(url, instance):
    direct = build_opener(ProxyHandler({}))
    for _ in range(8):
        try:
            with direct.open(url + '/api/health', timeout=0.5) as response:
                info = json.loads(response.read(4096))
            return isinstance(info, dict) and info.get('instance') == instance
        except (OSError, ValueError):
            time.sleep(0.15)
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--show-access', action='store_true', help='Show local login codes without starting a server')
    parser.add_argument('--open', action='store_true', help='Open the menu in the default browser')
    options = parser.parse_args()
    root = Path(os.environ.get('MENU_DATA_DIR', '.local')).resolve()
    if options.show_access:
        config = create_app({'ROOT': root}).config
        print(f"掌勺人登录口令：{config['ADMIN_PASSWORD']}")
        print(f"家人登录口令：{config['FAMILY_CODE']}")
        return 0

    host = os.environ.get('MENU_HOST', '127.0.0.1')
    try:
        port = int(os.environ.get('MENU_PORT', '8081'))
        if not 1 <= port <= 65535:
            raise ValueError()
    except ValueError:
        print('MENU_PORT 必须是 1 到 65535 的整数。', file=sys.stderr)
        return 1

    url = address_url(host, port)
    instance = hashlib.sha256(f'{os.path.normcase(str(root))}\n{host}'.encode()).hexdigest()
    try:
        listener = bind_socket(host, port)
    except OSError as error:
        if existing_instance(url, instance):
            print(f'家庭点菜已在运行：{url}')
            print('查看登录口令：project.bat access')
            if options.open:
                webbrowser.open(url)
            return 0
        print(f'无法监听 {host} 的 {port} 端口。请检查端口占用，或设置 MENU_PORT 后重试。\n{error}', file=sys.stderr)
        return 1

    with listener:
        app = create_app({'ROOT': root, 'INSTANCE': instance})
        logging.basicConfig()
        server = create_server(app, sockets=[listener], threads=8, max_request_body_size=app.config['MAX_CONTENT_LENGTH'])
        print(f'家庭点菜：{url}', flush=True)
        print('查看登录口令：在另一个窗口运行 project.bat access', flush=True)
        if options.open:
            webbrowser.open(url)
        server.run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
