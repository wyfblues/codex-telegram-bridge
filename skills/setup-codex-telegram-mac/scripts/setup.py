#!/usr/bin/env python3
"""Prepare and run a private, user-level install of the released macOS bridge."""

import argparse
from contextlib import closing
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import zipfile
from zoneinfo import ZoneInfo


LABEL = 'io.github.wyfblues.codex-telegram-bridge'
HOME = Path.home()
INSTALL = HOME / 'Library/Application Support/Codex Telegram Bridge'
RUNTIME = INSTALL / 'runtime'
PLIST = HOME / 'Library/LaunchAgents' / (LABEL + '.plist')
APP = '/Applications/ChatGPT.app/Contents/MacOS/ChatGPT'
CLI = Path(os.environ.get('CODEX_CLI', '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex'))
CODEX_HOME = Path(os.environ.get('CODEX_HOME', HOME / '.codex')).expanduser().resolve()
THREAD_DB = Path(os.environ.get('CODEX_THREAD_DB', CODEX_HOME / 'state_5.sqlite')).expanduser().resolve()
MANIFEST = Path(__file__).with_name('source.json')
REPO = 'https://codeload.github.com/wyfblues/codex-telegram-bridge/zip/'
MAX_ARCHIVE = 16 * 1024 * 1024
HEARTBEATS = ('poll', 'sender', 'worker', 'observer', 'controls')


class SetupError(Exception):
    pass


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise SetupError('安装目录必须是本人拥有的普通文件夹。')
    path.chmod(0o700)


def write_atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            temp.replace(path)
        finally:
            if temp.exists():
                temp.unlink()


def launchctl(*args):
    return subprocess.run(
        ['/bin/launchctl', *args], capture_output=True, text=True, timeout=12
    )


def service_loaded(label=LABEL):
    return launchctl('print', f'gui/{os.getuid()}/{label}').returncode == 0


def environment():
    return {
        'CODEX_CLI': str(CLI.resolve()),
        'CODEX_HOME': str(CODEX_HOME),
        'CODEX_THREAD_DB': str(THREAD_DB),
        'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
        'PYTHONDONTWRITEBYTECODE': '1',
    }


def preflight(project):
    ZoneInfo('Asia/Shanghai')
    if service_loaded('com.wyf.codex-telegram') and not service_loaded():
        raise SetupError('发现已有的 Codex Telegram 服务。请回到原服务查看状态。')
    if not project.is_dir() or project == HOME:
        raise SetupError('请指定 Codex 中打开的实际项目文件夹。')
    processes = subprocess.check_output(['/bin/ps', '-axo', 'comm='], text=True)
    if APP not in processes.splitlines() or not CLI.is_file():
        raise SetupError('请打开并登录安装在 /Applications 的 ChatGPT 桌面应用，再进入 Codex。')
    help_result = subprocess.run([str(CLI), 'queue', '--help'], capture_output=True, text=True, timeout=10)
    if help_result.returncode or '--thread' not in help_result.stdout:
        raise SetupError('本机 Codex CLI 缺少 queue --thread，请更新桌面应用后重试。')
    try:
        with closing(sqlite3.connect(THREAD_DB.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
            rows = conn.execute(
                "SELECT rollout_path FROM threads WHERE cwd=? AND source='vscode' AND archived=0",
                (str(project),),
            ).fetchall()
    except sqlite3.Error:
        raise SetupError('未读到 Codex 会话库。请先在桌面 Codex 中打开项目并完成一轮对话。') from None
    if not any(path and Path(path).is_file() for (path,) in rows):
        raise SetupError('该目录尚无可读取的桌面会话。请在这个项目中完成一轮简单对话，再重试。')


def verified_contents(manifest, payload):
    prefix = 'codex-telegram-bridge-' + manifest['commit'] + '/'
    contents = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for name, expected in manifest['files'].items():
            info = archive.getinfo(prefix + name)
            if info.file_size > 2 * 1024 * 1024:
                raise SetupError('下载文件体积超出预期。')
            data = archive.read(info)
            if hashlib.sha256(data).hexdigest() != expected:
                raise SetupError('下载文件的校验结果不一致。')
            contents[name] = data
    return contents


def stage_runtime():
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    private_dir(RUNTIME)
    if (RUNTIME / 'bridge.py').exists():
        for name, expected in manifest['files'].items():
            file = RUNTIME / name
            if file.is_symlink() or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != expected:
                raise SetupError('现有安装的源码与此 Skill 版本不同，请先核对现有安装。')
        return
    with urlopen(REPO + manifest['commit'], timeout=25) as response:
        payload = response.read(MAX_ARCHIVE + 1)
    if len(payload) > MAX_ARCHIVE:
        raise SetupError('下载包体积超出预期。')
    contents = verified_contents(manifest, payload)
    # bridge.py is the marker for a complete staging pass.
    for name in sorted(contents, key=lambda name: name == 'bridge.py'):
        write_atomic(RUNTIME / name, contents[name])


def prepare(project):
    if service_loaded():
        print('此 Skill 安装的桥接服务已加载，请先检查状态。')
        status()
        return
    preflight(project)
    private_dir(INSTALL)
    stage_runtime()
    helper = INSTALL / 'setup.py'
    if Path(__file__).resolve() != helper:
        write_atomic(helper, Path(__file__).read_bytes())
        write_atomic(helper.with_name('source.json'), MANIFEST.read_bytes())
    launcher = INSTALL / '安装并启动 Telegram Bridge.command'
    command = shlex.join([sys.executable, str(helper), 'install', '--project', str(project)])
    exports = ''.join(f'export {key}={shlex.quote(value)}\n' for key, value in environment().items())
    write_atomic(launcher, ('#!/bin/sh\n' + exports + 'exec ' + command + '\n').encode('utf-8'), 0o700)
    print('打开安装入口：' + str(launcher))


def configure(project):
    settings = RUNTIME / 'settings.json'
    token = RUNTIME / 'token'
    if token.is_symlink() or settings.is_symlink():
        raise SetupError('配对文件必须放在本机安装目录中。')
    if not settings.is_file():
        print('请在 BotFather 创建自己的专用 Bot。接下来在本机输入 Token，内容不会显示。', flush=True)
        subprocess.run([sys.executable, str(RUNTIME / 'bridge.py'), 'setup'], cwd=RUNTIME, check=True)
    config = json.loads(settings.read_text(encoding='utf-8'))
    if (not token.is_file() or not all(config.get(key) for key in ('chat_id', 'user_id', 'bot_id'))):
        raise SetupError('本机配对文件不完整，请检查原配对。')
    projects = config.setdefault('projects', {})
    if str(project) not in projects.values():
        alias = project.name
        if alias in projects:
            raise SetupError('已有同名项目，请在 Codex 中处理项目名冲突。')
        projects[alias] = str(project)
    config.update(
        execution_enabled=True, progress_cards_enabled=True,
        remote_controls_enabled=True, rich_messages_enabled=True,
    )
    write_atomic(settings, (json.dumps(config, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def agent_plist():
    python = str(Path(sys.executable).resolve())
    return {
        'Label': LABEL,
        'ProgramArguments': [python, str(RUNTIME / 'bridge.py'), 'run'],
        'WorkingDirectory': str(RUNTIME),
        'EnvironmentVariables': environment(),
        'RunAtLoad': True,
        'KeepAlive': True,
        'ThrottleInterval': 15,
        'StandardOutPath': str(RUNTIME / 'service.log'),
        'StandardErrorPath': str(RUNTIME / 'service-error.log'),
        'Umask': 0o077,
    }


def install(project):
    if not sys.stdin.isatty():
        raise SetupError('请在 Finder 双击安装入口，在本机终端完成配对。')
    private_dir(INSTALL)
    fd = os.open(INSTALL / 'install.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'rb+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SetupError('安装已在另一个窗口进行，请在那里继续。') from None
        install_locked(project)


def install_locked(project):
    if service_loaded():
        print('桥接服务已加载，保留原配置。')
        status()
        return
    preflight(project)
    stage_runtime()
    if PLIST.exists():
        try:
            old = plistlib.loads(PLIST.read_bytes())
        except (OSError, ValueError, plistlib.InvalidFileException):
            raise SetupError('已有同名启动项无法识别，请先在 Codex 检查。') from None
        if old.get('ProgramArguments', [])[1:] != [str(RUNTIME / 'bridge.py'), 'run']:
            raise SetupError('已有同名启动项指向其他程序，请先在 Codex 检查。')
    print('桥接服务会在此 Mac 上执行 Telegram 指令，并把新的 Codex 完成答复发给配对账号。', flush=True)
    configure(project)
    subprocess.run([sys.executable, str(RUNTIME / 'configure_menu.py')], cwd=RUNTIME, check=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(PLIST, plistlib.dumps(agent_plist()))
    result = launchctl('bootstrap', f'gui/{os.getuid()}', str(PLIST))
    if result.returncode and not service_loaded():
        raise SetupError('macOS 启动项加载失败。请在本机登录图形桌面后重试。')
    print('桥接服务已加载。请在 Telegram 发 /health，再发 /projects 选择项目和空闲会话。', flush=True)
    status()


def status():
    print('配对：' + ('已保存' if (RUNTIME / 'settings.json').is_file() else '未完成'))
    result = launchctl('print', f'gui/{os.getuid()}/{LABEL}')
    loaded = result.returncode == 0
    running = loaded and any(line.strip() == 'state = running' for line in result.stdout.splitlines())
    print('启动项：' + ('已加载' if loaded else '未加载'))
    try:
        uri = (RUNTIME / 'state.sqlite3').as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
            values = dict(conn.execute("SELECT key,value FROM kv WHERE key LIKE 'health:%'"))
        healthy = running and all(
            0 <= time.time() - float(values.get('health:' + key, 0)) < 90
            and not values.get('health:' + key + ':error')
            for key in HEARTBEATS
        )
    except (sqlite3.Error, ValueError):
        healthy = False
    print('运行检查：' + ('近期正常' if healthy else '待确认，请在 Telegram 发 /health'))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('prepare', 'install', 'status'))
    parser.add_argument('--project', type=Path)
    args = parser.parse_args()
    if sys.platform != 'darwin' or sys.version_info < (3, 9):
        raise SetupError('此版本需要 macOS 和 Python 3.9 或更高版本。')
    if args.command == 'status':
        status()
        return
    if not args.project or not args.project.is_absolute():
        parser.error('--project needs the absolute Codex project directory')
    if args.command == 'prepare':
        prepare(args.project)
    else:
        install(args.project)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except SetupError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f'安装步骤中断（{type(error).__name__}）。修复提示的问题后，可重新打开安装入口。', file=sys.stderr)
        sys.exit(1)
