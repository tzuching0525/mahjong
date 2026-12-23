#!/usr/bin/env python3
"""麻將 PvP 伺服器（只用 Python 標準庫，不需要安裝任何套件）

用法：
    python server.py            # 預設 port 8800（被占用會自動換）
    python server.py 9000       # 指定 port
    python server.py --online   # 另外開一個 Cloudflare 通道，給不同網路的朋友連
                                #（通道好了會自動打開瀏覽器；加 --no-browser 就不開）

同一個 Wi-Fi / 區網的朋友用瀏覽器打開啟動時印出的網址即可加入。
加上 --online 時會多印一個 https://….trycloudflare.com 網址，任何網路都能連。
"""
import json
import mimetypes
import os
import platform
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from engine import american
from engine.game import DEFAULT_OPTS, LENGTHS, VARIANTS, GameError, create_game

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, 'public')
TOOLS = os.path.join(ROOT, 'tools')
CODE_CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
AUTOPILOT_AFTER = 20      # 斷線幾秒後開始自動代打
POLL_WAIT = 20            # 長輪詢最多等幾秒（給不支援 SSE 的連線用）
POLL_GRACE = 8            # 長輪詢之間的空檔，幾秒內不算斷線
MAX_ROOMS = 500
ROOMS = {}
ROOMS_LOCK = threading.Lock()
TUNNEL = {'wanted': False, 'state': 'off', 'url': None, 'proc': None, 'browser': True}
# 在 Render 上跑時，平台會給 RENDER_EXTERNAL_HOSTNAME（例如 mahjong-xxxx.onrender.com）
CLOUD_URL = ('https://%s/' % os.environ['RENDER_EXTERNAL_HOSTNAME']
             if os.environ.get('RENDER_EXTERNAL_HOSTNAME') else None)

try:   # Windows 主控台可能是 cp950，避免印中文時當掉
    sys.stdout.reconfigure(errors='replace')
    sys.stderr.reconfigure(errors='replace')
except Exception:
    pass


class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


AM_CARD = american.card_public()


def clean_name(name):
    name = ' '.join(str(name or '').split())[:12]
    if not name:
        raise ApiError('請輸入暱稱')
    return name


def clean_options(variant, options):
    family = VARIANTS[variant]['family']
    o = dict(DEFAULT_OPTS)
    options = options or {}
    if options.get('length') in LENGTHS[family]:
        o['length'] = options['length']
    try:
        o['timer'] = max(0, min(120, int(options.get('timer', 0))))
        o['base'] = max(0, min(100000, int(options.get('base', o['base']))))
        o['tai'] = max(0, min(100000, int(options.get('tai', o['tai']))))
    except (TypeError, ValueError):
        raise ApiError('設定格式錯誤')
    o['red'] = bool(options.get('red', True))
    if options.get('charleston') in american.CHARLESTON:
        o['charleston'] = options['charleston']
    try:
        mv = int(options.get('minval', 0))
    except (TypeError, ValueError):
        mv = 0
    o['minval'] = mv if mv in american.MINVALS else 0
    return o


class Member:
    def __init__(self, name):
        self.name = name
        self.token = secrets.token_urlsafe(16)
        self.connections = 0      # 開著的 SSE 串流＋正在等的長輪詢
        self.last_seen = 0.0      # 上一次長輪詢結束的時間
        self.offline_since = None
        self.autopilot = False

    @property
    def online(self):
        return self.connections > 0 or time.time() - self.last_seen < POLL_GRACE


def mark_online(room, m):
    """A stream or poll from this player arrived (call with room.lock held)."""
    if m.offline_since is None:
        return
    m.offline_since = None
    if m.autopilot and room.game:
        room.game.log('%s 回來了' % m.name)
    m.autopilot = False
    room.bump()


class Room:
    def __init__(self, variant, options):
        with ROOMS_LOCK:
            if len(ROOMS) >= MAX_ROOMS:
                raise ApiError('伺服器上的房間太多了，請稍後再試', 503)
            while True:
                rid = ''.join(secrets.choice(CODE_CHARS) for _ in range(4))
                if rid not in ROOMS:
                    break
            ROOMS[rid] = self
        self.id = rid
        self.variant = variant
        self.options = options
        self.members = []
        self.host = None
        self.game = None
        self.chat = []
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.version = 0
        self.touched = time.time()
        self._cache = {}

    @property
    def capacity(self):
        return VARIANTS[self.variant]['n']

    def bump(self):
        self.version += 1
        self.touched = time.time()
        self._cache = {}
        self.cond.notify_all()

    def member(self, token):
        for m in self.members:
            if m.token == token:
                return m
        raise ApiError('找不到你的座位，請重新加入', 403)

    def add_member(self, name):
        names = {m.name for m in self.members}
        base, i = name, 2
        while name in names:
            name = '%s%d' % (base[:10], i)
            i += 1
        m = Member(name)
        m.offline_since = time.time()
        self.members.append(m)
        if self.host is None:
            self.host = m.token
        return m

    def view_json(self, m):
        if m.token in self._cache:
            return self._cache[m.token]
        seat = self.members.index(m)
        v = {
            'room': self.id, 'variant': self.variant,
            'variant_label': VARIANTS[self.variant]['label'],
            'options': self.options, 'capacity': self.capacity,
            'length_label': LENGTHS[VARIANTS[self.variant]['family']][self.options['length']][0],
            'members': [{'name': x.name, 'online': x.online, 'host': x.token == self.host}
                        for x in self.members],
            'me': seat, 'is_host': m.token == self.host,
            'game': self.game.view(seat) if self.game else None,
            'chat': self.chat[-30:], 'version': self.version,
        }
        data = json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self._cache[m.token] = data
        return data

    # ------------------------------------------------------------ actions
    def act(self, m, a):
        t = a.get('type')
        seat = self.members.index(m)
        is_host = m.token == self.host
        if t == 'chat':
            text = ' '.join(str(a.get('text') or '').split())[:120]
            if text:
                self.chat.append({'name': m.name, 'text': text, 't': time.time()})
                del self.chat[:-50]
            return
        if self.game is None:
            if t == 'start':
                if not is_host:
                    raise ApiError('只有房主可以開始')
                if len(self.members) != self.capacity:
                    raise ApiError('需要 %d 位玩家才能開始' % self.capacity)
                import random
                random.shuffle(self.members)
                self.game = create_game(self.variant, [x.name for x in self.members], self.options)
                return
            if t == 'rules':
                if not is_host:
                    raise ApiError('只有房主可以改規則')
                variant = a.get('variant', self.variant)
                if variant not in VARIANTS:
                    raise ApiError('未知的規則')
                if len(self.members) > VARIANTS[variant]['n']:
                    raise ApiError('目前人數超過這個規則的上限')
                self.variant = variant
                self.options = clean_options(variant, a.get('options') or self.options)
                return
            if t == 'leave':
                self.members.remove(m)
                if self.host == m.token:
                    self.host = self.members[0].token if self.members else None
                return
            if t == 'kick':
                if not is_host:
                    raise ApiError('只有房主可以請人離開')
                idx = int(a.get('seat', -1))
                if 0 <= idx < len(self.members) and self.members[idx] is not m:
                    self.members.pop(idx)
                return
            raise ApiError('遊戲還沒開始')
        if t == 'restart':
            if not is_host:
                raise ApiError('只有房主可以重開')
            if self.game.phase != 'over':
                raise ApiError('這場還沒結束')
            self.game = None
            return
        try:
            self.game.act(seat, a)
        except GameError as e:
            raise ApiError(str(e))


def find_room(rid):
    room = ROOMS.get(str(rid or '').upper().strip())
    if not room:
        raise ApiError('找不到房間（房號錯誤，或伺服器重開過）', 404)
    return room


# ---------------------------------------------------------------- HTTP layer
class Handler(BaseHTTPRequestHandler):
    server_version = 'MahjongPvP/0.1'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):   # keep the console quiet
        pass

    def send_bytes(self, data, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, status=200):
        self.send_bytes(json.dumps(obj, ensure_ascii=False).encode('utf-8'), status)

    def read_body(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            raise ApiError('資料格式錯誤')
        if n < 0 or n > 65536:
            raise ApiError('資料太大')
        raw = self.rfile.read(n) if n else b'{}'
        try:
            return json.loads(raw.decode('utf-8') or '{}')
        except ValueError:
            raise ApiError('資料格式錯誤')

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == '/api/stream':
                return self.stream(q)
            if url.path == '/api/poll':
                return self.poll(q)
            if url.path == '/api/state':
                room = find_room(q.get('room'))
                with room.lock:
                    data = room.view_json(room.member(q.get('token')))
                return self.send_bytes(data)
            if url.path == '/api/ping':     # 健康檢查；網頁也會定時打，讓雲端主機知道還有人在玩
                return self.send_bytes(b'{"ok":true}')
            if url.path == '/api/info':
                port = self.server.server_address[1]
                return self.send_json({
                    'lan': [] if CLOUD_URL else ['http://%s:%d/' % (ip, port) for ip in lan_ips()],
                    'tunnel': TUNNEL['state'], 'public': CLOUD_URL or TUNNEL['url'],
                    'variants': {k: v['label'] for k, v in VARIANTS.items()},
                    'lengths': {f: {k: v[0] for k, v in d.items()} for f, d in LENGTHS.items()},
                    'am_card': AM_CARD,
                })
            return self.static(url.path)
        except ApiError as e:
            self.send_json({'error': str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_POST(self):
        url = urlparse(self.path)
        try:
            body = self.read_body()
            if url.path == '/api/create':
                name = clean_name(body.get('name'))
                variant = body.get('variant')
                if variant not in VARIANTS:
                    raise ApiError('請選擇規則')
                room = Room(variant, clean_options(variant, body.get('options')))
                with room.lock:
                    m = room.add_member(name)
                    room.bump()
                print('[房間 %s] %s 建立了房間（%s）' % (room.id, name, VARIANTS[variant]['label']))
                return self.send_json({'room': room.id, 'token': m.token})
            if url.path == '/api/join':
                name = clean_name(body.get('name'))
                room = find_room(body.get('room'))
                with room.lock:
                    if room.game is not None:
                        # 遊戲中：同名且離線的座位可以拿回來（斷線重連）
                        for m in room.members:
                            if m.name == name and not m.online:
                                return self.send_json({'room': room.id, 'token': m.token})
                        raise ApiError('遊戲已經開始了。斷線的玩家請用原本的暱稱加入')
                    if len(room.members) >= room.capacity:
                        raise ApiError('房間已滿')
                    m = room.add_member(name)
                    room.bump()
                print('[房間 %s] %s 加入' % (room.id, m.name))
                return self.send_json({'room': room.id, 'token': m.token})
            if url.path == '/api/action':
                room = find_room(body.get('room'))
                with room.lock:
                    m = room.member(body.get('token'))
                    a = body.get('action') or {}
                    if not isinstance(a, dict):
                        raise ApiError('動作格式錯誤')
                    room.act(m, a)
                    room.bump()
                return self.send_json({'ok': True})
            raise ApiError('Not found', 404)
        except ApiError as e:
            self.send_json({'error': str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception:
            traceback.print_exc()
            self.send_json({'error': '伺服器錯誤'}, 500)

    def static(self, path):
        if path == '/':
            path = '/index.html'
        full = os.path.normpath(os.path.join(PUBLIC, path.lstrip('/')))
        if not full.startswith(PUBLIC + os.sep) or not os.path.isfile(full):
            raise ApiError('Not found', 404)
        with open(full, 'rb') as f:
            data = f.read()
        ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        if ctype.startswith('text/') or ctype in ('application/javascript', 'image/svg+xml'):
            ctype += '; charset=utf-8'
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(data)

    def stream(self, q):
        room = find_room(q.get('room'))
        with room.lock:
            m = room.member(q.get('token'))
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Accel-Buffering', 'no')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        with room.lock:
            m.connections += 1
            mark_online(room, m)
        sent = -1
        try:
            while True:
                with room.lock:
                    if room.version == sent:
                        room.cond.wait(timeout=15)
                    if m not in room.members:
                        data = b'event: kicked\ndata: {}\n\n'
                        gone = True
                    elif room.version != sent:
                        sent = room.version
                        data = b'data: ' + room.view_json(m) + b'\n\n'
                        gone = False
                    else:
                        data = b': ping\n\n'
                        gone = False
                self.wfile.write(data)
                self.wfile.flush()
                if gone:
                    break
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            with room.lock:
                m.connections -= 1
                if not m.online and m.offline_since is None:
                    m.offline_since = time.time()
                    room.bump()

    def poll(self, q):
        """Long-polling, for connections that buffer SSE (e.g. Cloudflare quick tunnels).

        Answers right away when the room changed since version `v`, otherwise
        waits up to POLL_WAIT seconds and answers {"same": true}.
        """
        room = find_room(q.get('room'))
        try:
            since = int(q.get('v', -1))
        except (TypeError, ValueError):
            since = -1
        with room.lock:
            m = room.member(q.get('token'))
            m.connections += 1
            try:
                mark_online(room, m)
                end = time.time() + POLL_WAIT
                while room.version == since and m in room.members:
                    left = end - time.time()
                    if left <= 0:
                        break
                    room.cond.wait(timeout=left)
                if m not in room.members:
                    data = b'{"kicked":true}'
                elif room.version == since:
                    data = b'{"same":true}'
                else:
                    data = room.view_json(m)
            finally:
                m.connections -= 1
                m.last_seen = time.time()
        self.send_bytes(data)


def lan_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith(('127.', '169.254.'))]


def ticker():
    while True:
        time.sleep(0.2)
        now = time.time()
        for rid, room in list(ROOMS.items()):
            try:
                with room.lock:
                    if room.game and room.game.tick(now):
                        room.bump()
                    # 用長輪詢的玩家沒有「斷線」事件，太久沒來就當作離線
                    for m in room.members:
                        if m.offline_since is None and not m.online:
                            m.offline_since = m.last_seen or now
                            room.bump()
                    # 斷線超過 AUTOPILOT_AFTER 秒的玩家自動代打，牌局不會卡住
                    if room.game:
                        for seat, m in enumerate(room.members):
                            if m.online or m.offline_since is None:
                                continue
                            if now - m.offline_since < AUTOPILOT_AFTER:
                                continue
                            if not m.autopilot:
                                m.autopilot = True
                                room.game.log('%s 斷線中，暫時自動代打' % m.name)
                                room.bump()
                            if room.game.auto_act(seat):
                                room.bump()
                    idle = now - room.touched
                    if idle > 6 * 3600 and not any(m.online for m in room.members):
                        with ROOMS_LOCK:
                            ROOMS.pop(rid, None)
            except Exception:
                traceback.print_exc()


def port_in_use(port):
    """True if some other program already answers on this port.

    On Windows two programs can listen on the same port (one on 127.0.0.1,
    one on 0.0.0.0) without an error, and localhost then reaches the other
    one, so we check by connecting first.
    """
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.3):
            return True
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(('0.0.0.0', port))
        s.close()
    except OSError:
        return True
    return False


# ---------------------------------------------------------------- 外網通道（Cloudflare quick tunnel）
CLOUDFLARED_DOWNLOAD = 'https://github.com/cloudflare/cloudflared/releases/latest/download/'
CLOUDFLARED_HELP = 'https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/'


def cloudflared_asset():
    system, machine = platform.system(), platform.machine().lower()
    if system == 'Windows':
        return 'cloudflared-windows-amd64.exe'
    if system == 'Linux':
        if machine in ('x86_64', 'amd64'):
            return 'cloudflared-linux-amd64'
        if machine in ('aarch64', 'arm64'):
            return 'cloudflared-linux-arm64'
    return None


def find_cloudflared():
    """Use an installed cloudflared, or download it once into ./tools."""
    exe = shutil.which('cloudflared')
    if exe:
        return exe
    local = os.path.join(TOOLS, 'cloudflared.exe' if os.name == 'nt' else 'cloudflared')
    if os.path.isfile(local):
        return local
    asset = cloudflared_asset()
    if not asset:
        print('這台電腦要先自己安裝 cloudflared（macOS：brew install cloudflared）：')
        print('  ' + CLOUDFLARED_HELP)
        return None
    print('第一次使用外網模式：下載 Cloudflare 通道程式 cloudflared（約 60 MB，只需要一次）…')
    os.makedirs(TOOLS, exist_ok=True)
    tmp = local + '.part'
    try:
        with urllib.request.urlopen(CLOUDFLARED_DOWNLOAD + asset, timeout=60) as r, open(tmp, 'wb') as f:
            total = int(r.headers.get('Content-Length') or 0)
            done, shown = 0, -1
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if total and done * 10 // total != shown:
                    shown = done * 10 // total
                    print('  %3d%%' % (shown * 10))
        os.replace(tmp, local)
        if os.name != 'nt':
            os.chmod(local, 0o755)
    except Exception as e:
        print('下載失敗：%s' % e)
        print('可以手動下載後放到 %s ：%s' % (local, CLOUDFLARED_HELP))
        try:
            os.remove(tmp)
        except OSError:
            pass
        return None
    return local


def tunnel_works(url):
    """Ask Cloudflare's edge directly whether it routes this hostname to us.

    Goes to a trycloudflare.com edge address instead of looking the new name
    up locally, so Windows' DNS cache cannot remember an early "not found".
    """
    host = urlparse(url).hostname
    try:
        ip = socket.gethostbyname('trycloudflare.com')
        ctx = ssl.create_default_context()
        with socket.create_connection((ip, 443), timeout=8) as raw:
            with ctx.wrap_socket(raw, server_hostname=host) as s:
                s.sendall(('GET /api/info HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n' % host).encode())
                head = s.recv(32)
        return head.startswith((b'HTTP/1.1 200', b'HTTP/1.0 200'))
    except (OSError, ValueError):
        return False


def wait_reachable(url, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if tunnel_works(url):
            return True
        time.sleep(3)
    return False


def start_cloudflared(exe, port):
    """Start one quick tunnel. Returns (process, url or None, recent log lines)."""
    cmd = [exe, 'tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:%d' % port]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
    found, tail = {}, []
    got = threading.Event()

    def reader():   # keeps reading so cloudflared never blocks on a full pipe
        for line in proc.stderr:
            tail.append(line.rstrip())
            del tail[:-12]
            m = re.search(r'https://[-a-z0-9]+\.trycloudflare\.com', line)
            if m and 'url' not in found and not m.group(0).startswith('https://api.'):
                found['url'] = m.group(0) + '/'
                got.set()
        got.set()

    threading.Thread(target=reader, daemon=True).start()
    got.wait(40)
    return proc, found.get('url'), tail


def run_tunnel(port, attempts=3):
    """Open a Cloudflare quick tunnel to this server (no Cloudflare account needed).

    The https://….trycloudflare.com address is new every time and stops
    working when this window is closed. The invite link switches to it only
    after Cloudflare actually routes it; a tunnel that never becomes
    reachable is replaced by a fresh one.
    """
    TUNNEL['state'] = 'starting'
    exe = find_cloudflared()
    if not exe:
        TUNNEL['state'] = 'failed'
        print('外網模式沒有啟動；同網路的朋友還是可以用上面的區網網址連。')
        return
    for attempt in range(1, attempts + 1):
        print('正在建立外網通道（第 %d/%d 次，約 10～40 秒）…' % (attempt, attempts))
        try:
            proc, url, tail = start_cloudflared(exe, port)
        except OSError as e:
            print('cloudflared 無法執行：%s' % e)
            break
        TUNNEL['proc'] = proc
        if url and wait_reachable(url, 45):
            TUNNEL['url'], TUNNEL['state'] = url, 'ok'
            announce_tunnel(url)
            proc.wait()
            if TUNNEL['proc'] is proc:     # 不是我們自己關的
                TUNNEL['url'], TUNNEL['state'] = None, 'failed'
                print('\n外網通道中斷了（cloudflared 的最後訊息如下）：')
                for line in tail:
                    print('  ' + line)
                print('同網路的朋友還是可以用區網網址；要再開外網，請重新啟動 start-online.bat。')
            return
        print('  這個外網網址沒有生效%s，換一個再試。' % ('（%s）' % url if url else ''))
        stop_tunnel()
    TUNNEL['state'] = 'failed'
    print('=' * 52)
    print(' 外網通道沒有建立成功。')
    print(' 常見原因：Cloudflare 的免費快速通道暫時有問題（新網址不生效），')
    print(' 或是這個網路擋住了 Cloudflare。可以：')
    print('   1. 過幾分鐘後關掉這個視窗，重新啟動 start-online.bat')
    print('   2. 改用 VS Code 的「連接埠」轉送，見 README 的「不同網路的朋友」')
    print(' 同網路的朋友還是可以用上面的區網網址。')
    print('=' * 52)


def announce_tunnel(url):
    print('=' * 52)
    print(' 外網網址（不同網路的朋友用這個）：')
    print('   ' + url)
    print(' 這個網址每次啟動都會不一樣，關掉這個視窗就失效。')
    print(' 在房間裡按「複製邀請連結」就會是這個網址。')
    print('=' * 52)


def stop_tunnel():
    proc, TUNNEL['proc'] = TUNNEL['proc'], None
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    args = sys.argv[1:]
    TUNNEL['wanted'] = '--online' in args
    TUNNEL['browser'] = '--no-browser' not in args
    ports = [a for a in args if a.isdigit()]
    if CLOUD_URL:
        # 雲端主機：一定要用平台給的 PORT（Render 預設 10000），不能自己換
        port = asked = int(ports[0]) if ports else int(os.environ.get('PORT', 10000))
    else:
        asked = int(ports[0]) if ports else int(os.environ.get('PORT', 8800))
        port = asked
        while port_in_use(port):
            port += 1
            if port > asked + 50:
                print('找不到可用的 port，請指定別的：python server.py 9000')
                return
        if port != asked:
            print('port %d 已經被別的程式使用，改用 %d' % (asked, port))
    httpd = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=ticker, daemon=True).start()
    print('=' * 52)
    print(' 麻將 PvP 伺服器已啟動')
    if CLOUD_URL:
        print(' 公開網址：   %s（port %d）' % (CLOUD_URL, port))
    else:
        print(' 你自己：     http://localhost:%d/' % port)
        for ip in lan_ips():
            print(' 同網路朋友： http://%s:%d/' % (ip, port))
        print(' 按 Ctrl+C 關閉伺服器')
    print('=' * 52)
    if TUNNEL['wanted'] and not CLOUD_URL:
        threading.Thread(target=run_tunnel, args=(port,), daemon=True).start()
        if TUNNEL['browser']:   # 房間畫面會自己等外網網址好了再換邀請連結
            webbrowser.open('http://localhost:%d/' % port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\n伺服器已關閉')
    finally:
        stop_tunnel()


if __name__ == '__main__':
    main()
