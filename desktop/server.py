#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
누룽지 다이어리 · Windows PC 실행기 (Python 표준 라이브러리만 사용)

  python server.py            실행 + 브라우저(Edge/Chrome 앱 모드) 열기
  python server.py --no-open  서버만 실행

하는 일
  · 이 폴더의 www/ 를 http://127.0.0.1:8791 로 서비스한다 (앱 화면 그대로)
  · 구글 OAuth(데스크톱 앱 · PKCE 루프백)로 드라이브 접근 토큰을 이 PC에만 저장한다
  · 앱 화면의 구글 드라이브 요청을 대신 보내 준다 (/api/google, /api/upload)
  · 앱 화면이 만든 JSON 사본을 데이터/ 폴더에 자동으로 남긴다 (/api/local/backup)
  · 화면이 직접 부를 수 없는 시세·날씨 API 를 대신 불러 준다 (/api/net, 허용 주소만 · v1.5.7)
  · 사용자가 넣은 구글 캘린더 비공개 iCal(.ics) 주소를 대신 불러 준다 (/api/ics · v1.7.1,
    http/https 주소만 · 10MB 제한 · 이 기기 화면에서만 부를 수 있음)

외부로 나가는 통신은 googleapis.com, 아래 NET_ALLOWED 의 시세·날씨 주소, 그리고
사용자가 직접 넣은 iCal(.ics) 주소뿐입니다 (127.0.0.1 에서만 접속 허용 · 읽기(GET)만).
"""
import base64
import hashlib
import json
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ── v1.5.6 ── 이 파일이 있는 폴더를 sys.path 에 먼저 넣는다.
#   Windows 내장 파이썬(python-embed)은 python312._pth 가 있으면 스크립트가 있는 폴더를
#   sys.path 에 넣지 않는다. 그래서 아래 `import updater` 가 ModuleNotFoundError 로 죽었고,
#   pythonw.exe(검은 창 없는 실행)라 화면·로그도 없이 아무 반응 없이 사라졌다 (v1.5.5 PC 설치형).
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# pythonw.exe 에서는 stdout/stderr 가 없다 → 로그 파일로 돌린다.
# 위 import 들보다 먼저 해 두어야 이후 어떤 import·초기화 오류도 실행로그.txt 에 남는다.
if sys.stdout is None or sys.stderr is None:
    _logdir = os.path.join(HERE, "데이터")
    try:
        os.makedirs(_logdir, exist_ok=True)
        _log = open(os.path.join(_logdir, "실행로그.txt"), "a", encoding="utf-8", buffering=1)
        sys.stdout = _log
        sys.stderr = _log
        print("\n=== %s ===" % time.strftime("%Y-%m-%d %H:%M:%S"))
    except Exception:
        pass

try:
    import updater            # 같은 폴더의 업데이트 모듈 (v1.5.5)
except Exception as _e:       # 업데이트 모듈이 없거나 깨져도 다이어리 자체는 열린다
    import traceback
    print("[업데이트 모듈 불러오기 실패] %s" % _e)
    traceback.print_exc()
    updater = None

WWW = os.path.join(HERE, "www")
DATA = os.path.join(HERE, "데이터")
CONFIG_PATH = os.path.join(HERE, "config.json")
TOKEN_PATH = os.path.join(DATA, "구글토큰.json")
BACKUP_PATH = os.path.join(DATA, "누룽지_다이어리_로컬백업.json")
APP_VERSION = "1.7.1"
if updater is not None:
    updater.CURRENT_FALLBACK = APP_VERSION

SCOPE = ("openid https://www.googleapis.com/auth/userinfo.email "
         "https://www.googleapis.com/auth/drive.file")
ALLOWED_HOSTS = ("https://www.googleapis.com/", "https://oauth2.googleapis.com/",
                 "https://www.googleapis.com/upload/")

# ── v1.5.7 ── 코스피·코스닥 지수와 날씨를 PC 화면이 직접 부르면 브라우저가 막는다(CORS).
#   네이버 금융은 다른 사이트에 열어 주는 응답 헤더(Access-Control-Allow-Origin)가 없어서,
#   127.0.0.1 페이지에서 fetch 하면 'Failed to fetch' 로 끝났다(폰 앱은 네이티브가 대신 불러 문제 없음).
#   그래서 이 작은 서버가 대신 불러 글자 그대로 돌려준다. 읽기(GET)만·아래 주소만 허용한다.
NET_ALLOWED = (
    "https://api.finance.naver.com/",
    "https://polling.finance.naver.com/",
    "https://m.stock.naver.com/",
    "https://api.open-meteo.com/",
    "https://geocoding-api.open-meteo.com/",
    "https://api.bigdatacloud.net/",
)
NET_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 NurungjiDiary/" + APP_VERSION)

# ── v1.7.1 ── 구글 캘린더 'iCal 형식의 비공개 주소'(.ics)를 PC 서버가 대신 불러 준다.
#   화면(127.0.0.1)이 calendar.google.com 을 직접 부르면 CORS 로 막히므로 여기서 받아 온다.
#   http/https 주소만 · 한 파일 10MB 까지 (기본 외부 통신에 더해지는 유일한 예외다).
ICS_MAX_BYTES = 10 * 1024 * 1024
ICS_TIMEOUT = 30

MOCK = {"on": False, "files": {}, "seq": 0, "connected": False}

STATE = {
    "port": 8791,
    "client_id": "",
    "client_secret": "",
    "device_name": "",
    "pending": None,      # 진행 중인 OAuth (state, verifier, redirect)
    "last_error": "",
    "last_error_kind": "",   # expired | client | transient | canceled  (v1.7.0)
    "lock": threading.Lock(),
    # 업데이트 진행 상태 (v1.5.5) — 화면이 /api/update/status 로 물어본다
    "update": {"stage": "", "got": 0, "total": 0, "error": "", "done": False, "name": ""},
}


# ---------------------------------------------------------------- 설정
def load_config():
    cfg = {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f) or {}
    except Exception:
        cfg = {}
    STATE["client_id"] = str(cfg.get("clientId") or "").strip()
    STATE["client_secret"] = str(cfg.get("clientSecret") or "").strip()
    STATE["device_name"] = str(cfg.get("deviceName") or "").strip()
    try:
        STATE["port"] = int(cfg.get("port") or 8791)
    except Exception:
        STATE["port"] = 8791
    return cfg


def save_config():
    cfg = {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f) or {}
    except Exception:
        cfg = {}
    cfg.update({
        "clientId": STATE["client_id"],
        "clientSecret": STATE["client_secret"],
        "port": STATE["port"],
        "deviceName": STATE["device_name"] or socket.gethostname(),
    })
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- 토큰
def token_load():
    try:
        with open(TOKEN_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def token_save(t):
    os.makedirs(DATA, exist_ok=True)
    tmp = TOKEN_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(t, f, ensure_ascii=False)
    os.replace(tmp, TOKEN_PATH)
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except Exception:
        pass


def token_post(params):
    body = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


class TokenFail(Exception):
    """구글 토큰 교환/갱신 실패 — 종류를 나눠 화면에 이유를 그대로 전한다 (v1.7.0).
       · expired   : 리프레시 토큰이 죽었다(7일 만료·사용자 철회) → 다시 연결하면 풀린다
       · client    : 클라이언트 ID·보안 비밀 짝이 맞지 않는다 → 설정을 고쳐야 한다
       · transient : 구글이 잠깐 막혔다(5xx·429) → 토큰은 살려 두고 다음에 다시
    """

    def __init__(self, kind, message, status=0, detail=""):
        super().__init__(message)
        self.kind = kind
        self.status = status
        self.detail = detail


def _token_error(status, raw):
    """토큰 응답 본문을 읽어 실패 종류를 정한다"""
    try:
        j = json.loads(raw or "{}")
    except Exception:
        j = {}
    err = str(j.get("error") or "")
    desc = str(j.get("error_description") or "")
    detail = ("HTTP %s · %s %s" % (status, err, desc)).strip()
    if err == "invalid_client" or status == 401:
        if not STATE.get("client_secret"):
            msg = ("이 PC 설정에 클라이언트 보안 비밀이 없습니다 — 개인용 설치본으로 덮어설치하거나 "
                   "설정 → 고급 칸에 GOCSPX-… 를 넣어 주세요 (HTTP 401 invalid_client)")
        else:
            msg = ("구글 클라이언트 ID·보안 비밀이 맞지 않습니다 (HTTP 401 invalid_client) — "
                   "설정의 두 칸을 Google Cloud 콘솔 값과 같게 맞춰 주세요")
        return TokenFail("client", msg, status, detail)
    if err in ("invalid_grant", "unauthorized_client") or status in (400, 403):
        msg = ("구글 연결이 만료되었습니다 (7일) — [다시 연결]을 눌러 한 번만 다시 승인해 주세요"
               + (" · %s" % desc if desc else ""))
        return TokenFail("expired", msg, status, detail)
    if status == 429 or status >= 500:
        return TokenFail("transient", "구글 서버가 잠시 응답하지 않습니다 — 잠시 뒤 자동으로 다시 시도합니다", status, detail)
    msg = "구글 토큰을 갱신하지 못했습니다" + (" — %s" % (desc or err) if (desc or err) else "")
    return TokenFail("expired", msg, status, detail)


def access_token(force=False):
    t = token_load()
    if not t.get("access_token"):
        return None
    # 이 PC 의 설정(클라이언트 ID)과 다른 클라이언트로 발급된 토큰이면, 갱신해도 계속 401 이 난다 (v1.7.0)
    tok_cid = str(t.get("client_id") or "").strip()
    cur_cid = str(STATE["client_id"] or "").strip()
    if tok_cid and cur_cid and tok_cid != cur_cid:
        STATE["last_error"] = ("이 PC 에 저장된 구글 토큰은 다른 클라이언트 ID(%s…)로 발급됐습니다 — "
                               "[다시 연결]을 눌러 지금 설정으로 다시 승인해 주세요" % tok_cid[:16])
        STATE["last_error_kind"] = "expired"
        return None
    if not force and float(t.get("expires_at") or 0) > time.time() + 90:
        return t["access_token"]
    rt = t.get("refresh_token")
    if not rt:
        STATE["last_error"] = "구글 연결이 만료되었습니다 (7일) — [다시 연결]을 눌러 주세요"
        STATE["last_error_kind"] = "expired"
        return None if force else t.get("access_token")
    params = {"client_id": STATE["client_id"], "refresh_token": rt, "grant_type": "refresh_token"}
    if STATE["client_secret"]:
        params["client_secret"] = STATE["client_secret"]
    try:
        j = token_post(params)
        t["access_token"] = j.get("access_token") or t.get("access_token")
        t["expires_at"] = time.time() + float(j.get("expires_in") or 3500)
        token_save(t)
        if STATE["last_error_kind"] in ("transient", ""):
            STATE["last_error"] = ""
            STATE["last_error_kind"] = ""
        return t["access_token"]
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        fail = _token_error(e.code, detail)
        STATE["last_error"] = str(fail)
        STATE["last_error_kind"] = fail.kind
        return None
    except Exception:
        # 네트워크·시간 초과 — 토큰은 살리고 이유만 남긴다
        STATE["last_error"] = "구글에 연결하지 못했습니다 — 인터넷 연결을 확인해 주세요"
        STATE["last_error_kind"] = "transient"
        return t.get("access_token")


def fetch_email(token):
    try:
        req = urllib.request.Request("https://www.googleapis.com/oauth2/v3/userinfo")
        req.add_header("Authorization", "Bearer " + token)
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8")).get("email", "")
    except Exception:
        return ""


# ---------------------------------------------------------------- HTTP 핸들러
class Handler(BaseHTTPRequestHandler):
    server_version = "NurungjiDiary/" + APP_VERSION
    protocol_version = "HTTP/1.1"

    # --- 잡음 줄이기
    def log_message(self, fmt, *args):
        pass

    # --- 공통
    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return b""
        return self.rfile.read(n)

    def _origin_ok(self):
        """다른 웹사이트가 이 PC 서버를 부르지 못하게 한다 (CSRF 방지)."""
        origin = self.headers.get("Origin") or ""
        if not origin:
            return True
        return ("127.0.0.1:%d" % STATE["port"]) in origin or ("localhost:%d" % STATE["port"]) in origin

    # --- GET
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/info":
            t = token_load()
            return self._json({
                "app": "nurungji-diary-pc", "version": APP_VERSION,
                "clientId": STATE["client_id"], "clientConfigured": bool(STATE["client_id"]),
                "connected": bool(t.get("access_token")),
                "email": t.get("email", ""),
                "clientSecretSet": bool(STATE["client_secret"]),
                "lastErrorKind": STATE.get("last_error_kind") or "",
                "deviceName": STATE["device_name"] or socket.gethostname(),
                "dataDir": DATA,
            })
        if path == "/api/update/check":
            return self._update_check()
        if path == "/api/update/status":
            return self._json(dict(STATE["update"], current=APP_VERSION))
        if path == "/api/oauth/status":
            t = token_load()
            kind = STATE.get("last_error_kind") or ""
            return self._json({
                # 'client'(설정 불일치)·'expired'(다시 연결) 일 때만 연결이 끊긴 것으로 본다 —
                # 잠시 막힌 것(transient)은 연결을 유지한다 (v1.7.0)
                "connected": bool(t.get("access_token")) and kind not in ("expired", "client", "canceled"),
                "email": t.get("email", ""),
                "clientId": STATE["client_id"],
                "clientSecret": bool(STATE["client_secret"]),
                "error": STATE["last_error"],
                "errorKind": kind,
            })
        if path == "/api/local/backup":
            try:
                with open(BACKUP_PATH, "r", encoding="utf-8") as f:
                    return self._json({"json": f.read(), "savedAt": int(os.path.getmtime(BACKUP_PATH) * 1000)})
            except Exception:
                return self._json({"json": None, "savedAt": 0})
        if path == "/api/mock/state":
            if not MOCK["on"]:
                return self._json({"error": "mock off"}, 404)
            files = [{"id": f["id"], "name": f["name"], "size": len(f["data"]), "parents": f["parents"]}
                     for f in MOCK["files"].values()]
            sync_file = next((f for f in MOCK["files"].values() if f["name"] == "nurungji_diary_sync.json"), None)
            body = None
            if sync_file:
                try:
                    body = json.loads(sync_file["data"].decode("utf-8"))
                except Exception:
                    body = None
            return self._json({"files": files, "sync": body})
        if path == "/oauth2callback":
            return self._oauth_callback(urllib.parse.urlparse(self.path).query)
        return self._static(path)

    # --- POST
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not self._origin_ok():
            return self._json({"error": "잘못된 접근"}, 403)
        try:
            if path == "/api/google":
                return self._google()
            if path == "/api/upload":
                return self._upload()
            if path == "/api/oauth/start":
                return self._oauth_start()
            if path == "/api/oauth/config":
                return self._oauth_config()
            if path == "/api/oauth/disconnect":
                return self._oauth_disconnect()
            if path == "/api/local/backup":
                return self._local_backup()
            if path == "/api/net":
                return self._net()
            if path == "/api/ics":
                return self._ics()
            if path == "/api/update/apply":
                return self._update_apply()
            if path == "/api/quit":
                threading.Thread(target=lambda: (time.sleep(0.4), os._exit(0)), daemon=True).start()
                return self._json({"ok": True})
        except Exception as e:
            return self._json({"status": 0, "error": "%s: %s" % (type(e).__name__, e)}, 200)
        return self._json({"error": "없는 경로"}, 404)

    # --- 시세·날씨 대신 불러 주기 (v1.5.7)
    def _net(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"status": 0, "error": "요청을 읽을 수 없습니다"})
        url = str(reqj.get("url") or "")
        if not url.startswith(NET_ALLOWED):
            return self._json({"status": 0, "error": "허용되지 않은 주소"})
        if str(reqj.get("method") or "GET").upper() != "GET":
            return self._json({"status": 0, "error": "읽기 요청만 대신 보냅니다"})
        req = urllib.request.Request(url, method="GET")
        req.add_header("User-Agent", NET_UA)
        # 화면이 보낸 헤더는 Accept 하나만, 짧고 한 줄일 때만 그대로 쓴다
        acc = str((reqj.get("headers") or {}).get("Accept") or "").strip()
        if acc and len(acc) <= 120 and "\n" not in acc and "\r" not in acc:
            req.add_header("Accept", acc)
        ctype = ""
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = resp.read(4000000)
                code = resp.status
                ctype = resp.headers.get("Content-Type", "") or ""
        except urllib.error.HTTPError as e:
            try:
                raw = e.read() or b""
            except Exception:
                raw = b""
            code = e.code
        except Exception as e:
            return self._json({"status": 0, "error": "%s: %s" % (type(e).__name__, e)})
        return self._json({"status": code, "contentType": ctype,
                           "body": raw.decode("utf-8", "replace")})

    # --- 구글 캘린더 .ics 대신 불러 주기 (v1.7.1)
    def _ics_url_ok(self, url):
        """iCal 주소인지 — http(https) 만 · 4096자 이하 · .ics/ical 모양의 주소"""
        if not url or len(url) > 4096:
            return False
        try:
            p = urllib.parse.urlparse(url)
        except Exception:
            return False
        if p.scheme not in ("http", "https") or not p.netloc:
            return False
        low = ((p.path or "") + "?" + (p.query or "")).lower()
        host = (p.hostname or "").lower()
        return (".ics" in low) or ("ical" in low) or host.endswith("calendar.google.com")

    def _ics(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"status": 0, "error": "요청을 읽을 수 없습니다"})
        url = str(reqj.get("url") or "").strip()
        if not self._ics_url_ok(url):
            return self._json({"status": 0, "error": "https:// 로 시작하는 iCal(.ics) 주소만 불러올 수 있습니다"})
        req = urllib.request.Request(url, method="GET")
        req.add_header("User-Agent", NET_UA)
        req.add_header("Accept", "text/calendar, text/plain, */*")
        try:
            with urllib.request.urlopen(req, timeout=ICS_TIMEOUT) as resp:
                cl = resp.headers.get("Content-Length") or ""
                if cl.isdigit() and int(cl) > ICS_MAX_BYTES:
                    return self._json({"status": 413, "error": "10MB 를 넘는 .ics 는 불러올 수 없습니다"})
                raw = resp.read(ICS_MAX_BYTES + 1)
                code = resp.status
        except urllib.error.HTTPError as e:
            return self._json({"status": e.code or 0,
                               "error": "주소를 읽지 못했습니다 (HTTP %d)" % (e.code or 0)})
        except Exception as e:
            return self._json({"status": 0, "error": "%s: %s" % (type(e).__name__, e)})
        if len(raw) > ICS_MAX_BYTES:
            return self._json({"status": 413, "error": "10MB 를 넘는 .ics 는 불러올 수 없습니다"})
        return self._json({"status": code, "bytes": len(raw), "body": raw.decode("utf-8", "replace")})

    # --- 업데이트 (v1.5.5)
    def _update_unavailable(self):
        return self._json({"ok": False, "current": APP_VERSION, "installed": False,
                           "error": "업데이트 모듈을 불러오지 못했습니다 — 설치 폴더의 '데이터/실행로그.txt'를 확인해 주세요"})

    def _update_check(self):
        if updater is None:
            return self._update_unavailable()
        installed = updater.is_installed(HERE)
        try:
            info = updater.fetch_latest()
        except Exception as e:
            return self._json({"ok": False, "current": APP_VERSION, "installed": installed,
                               "error": "%s: %s" % (type(e).__name__, e)})
        asset = updater.pick_asset(info["assets"], installed)
        # v1.6.0 — API 가 막혀 릴리즈 웹 페이지에서 읽었으면 파일 크기가 비어 있다. HEAD 로 채운다.
        if asset and not asset.get("size"):
            updater.resolve_size(asset)
        return self._json({
            "ok": True, "current": APP_VERSION, "installed": installed,
            "mode": "installer" if installed else "portable",
            "latest": info["version"], "tag": info["tag"], "name": info["name"],
            "notes": info["notes"], "page": info["page"], "published": info["published"],
            "newer": updater.is_newer(info["version"], APP_VERSION),
            "asset": asset,
            "source": info.get("source", "api"),
        })

    def _update_apply(self):
        if updater is None:
            return self._update_unavailable()
        try:
            req = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"ok": False, "error": "요청을 읽지 못했습니다"}, 400)
        installed = updater.is_installed(HERE)
        mode = "installer" if installed else "portable"
        url = str(req.get("url") or "")
        if not updater.url_allowed(url, mode):
            return self._json({"ok": False, "error": "이 저장소의 업데이트 파일 주소가 아닙니다"}, 400)
        if STATE["update"].get("stage") in ("download", "verify", "apply"):
            return self._json({"ok": False, "error": "이미 업데이트를 받고 있습니다"}, 409)
        # 화면이 보낸 크기·SHA-256 을 그대로 믿지 않고, 릴리즈에서 다시 읽어 확인한다
        try:
            info = updater.fetch_latest()
            asset = updater.pick_asset(info["assets"], installed)
        except Exception as e:
            return self._json({"ok": False, "error": "릴리즈를 다시 확인하지 못했습니다: %s" % e}, 502)
        if not asset or asset["url"] != url:
            return self._json({"ok": False, "error": "릴리즈의 업데이트 파일과 주소가 다릅니다"}, 409)
        if not asset.get("size"):
            updater.resolve_size(asset)       # v1.6.0 — 웹 페이지에서 읽은 경우 크기를 채운다
        if not asset.get("sha256") and not asset.get("size"):
            return self._json({"ok": False, "error": "릴리즈에 확인 기록이 없어 설치할 수 없습니다"}, 409)
        size = int(asset.get("size") or 0)
        sha = str(asset.get("sha256") or "").strip().lower()
        name = asset["name"]
        # v1.6.0 — 설치형은 ‘설치 프로그램이 조용히 실패’할 때를 대비해 포터블 zip 도 함께 받아 둔다
        fallback = updater.pick_portable(info["assets"]) if mode == "installer" else None
        if fallback and not fallback.get("size"):
            updater.resolve_size(fallback)
        STATE["update"].update({"stage": "download", "got": 0, "total": size,
                                "error": "", "done": False, "name": name})

        def work():
            folder = updater.update_dir()
            dest = os.path.join(folder, name)
            try:
                updater.cleanup_old(folder)
                updater.download(url, dest, progress=lambda got, total: STATE["update"].update(
                    {"got": got, "total": total or size}))
                STATE["update"]["stage"] = "verify"
                ok, why = updater.verify_file(dest, size, sha, mode)
                if not ok:
                    raise RuntimeError(why)
                STATE["update"]["stage"] = "apply"
                cfg_backup = ""
                try:
                    cfg = os.path.join(HERE, "config.json")
                    if os.path.isfile(cfg):
                        cfg_backup = os.path.join(folder, "config.json")
                        with open(cfg, "rb") as f:
                            data = f.read()
                        with open(cfg_backup, "wb") as f:
                            f.write(data)
                except Exception:
                    cfg_backup = ""
                if mode == "portable":
                    extracted = os.path.join(folder, "extracted")
                    import shutil
                    shutil.rmtree(extracted, ignore_errors=True)
                    updater.safe_extract(dest, extracted)
                fb_path = ""
                if mode == "installer" and fallback:
                    try:
                        fb_path = os.path.join(folder, fallback["name"])
                        updater.download(fallback["url"], fb_path)
                        ok2, _why2 = updater.verify_file(fb_path, int(fallback.get("size") or 0),
                                                         str(fallback.get("sha256") or ""), "portable")
                        if not ok2:
                            fb_path = ""
                    except Exception:
                        fb_path = ""
                ok, why = updater.prepare_apply(mode, dest, HERE, os.getpid(), cfg_backup,
                                                fallback=fb_path, want_version=info["version"])
                if not ok:
                    raise RuntimeError(why)
                STATE["update"].update({"stage": "done", "done": True, "error": ""})
                threading.Thread(target=lambda: (time.sleep(1.5), os._exit(0)), daemon=True).start()
            except Exception as e:
                STATE["update"].update({"stage": "error", "done": False,
                                        "error": "%s: %s" % (type(e).__name__, e)})

        threading.Thread(target=work, daemon=True).start()
        return self._json({"ok": True, "started": True, "mode": mode, "name": name})

    # --- 정적 파일
    def _static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        rel = urllib.parse.unquote(path.lstrip("/"))
        full = os.path.normpath(os.path.join(WWW, rel))
        if not full.startswith(os.path.normpath(WWW)):
            return self._send(403, "forbidden")
        if not os.path.isfile(full):
            return self._send(404, "not found")
        ext = os.path.splitext(full)[1].lower()
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".ttf": "font/ttf",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".svg": "image/svg+xml",
            ".txt": "text/plain; charset=utf-8",
            ".ico": "image/x-icon",
        }.get(ext, "application/octet-stream")
        try:
            with open(full, "rb") as f:
                data = f.read()
        except Exception:
            return self._send(500, "error")
        self._send(200, data, ctype)

    # --- 가짜 드라이브 (점검용: python server.py --mock)
    def _mock(self):
        if MOCK["on"]:
            MOCK["connected"] = True

    # --- 구글 요청 대행
    def _google(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"status": 0, "error": "요청을 읽을 수 없습니다"})
        url = str(reqj.get("url") or "")
        if not url.startswith(ALLOWED_HOSTS):
            return self._json({"status": 0, "error": "허용되지 않은 주소"})
        token = access_token()
        if not token:
            kind = STATE.get("last_error_kind") or ""
            if kind == "transient":                 # 잠시 막힘 — 토큰을 지우지말고 그대로 다시 시도하게 (v1.7.0)
                return self._json({"status": 503, "body": "transient", "error": STATE["last_error"]})
            return self._json({"status": 401, "body": "not_connected", "errorKind": kind,
                               "error": STATE["last_error"] or "구글 연결이 필요합니다"})
        method = str(reqj.get("method") or "GET").upper()
        body = reqj.get("body")
        data = body.encode("utf-8") if isinstance(body, str) and body else None
        headers = reqj.get("headers") or {}
        try:
            code, payload = self._do_google(url, method, data, headers, token, bool(reqj.get("asBase64")))
            return self._json(payload if isinstance(payload, dict) else {"status": code, "body": payload})
        except Exception as e:
            return self._json({"status": 0, "error": "%s: %s" % (type(e).__name__, e)})

    def _upload(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"status": 0, "error": "요청을 읽을 수 없습니다"})
        url = str(reqj.get("url") or "")
        if not url.startswith(ALLOWED_HOSTS):
            return self._json({"status": 0, "error": "허용되지 않은 주소"})
        token = access_token()
        if not token:
            kind = STATE.get("last_error_kind") or ""
            if kind == "transient":
                return self._json({"status": 503, "body": "transient", "error": STATE["last_error"]})
            return self._json({"status": 401, "body": "not_connected", "errorKind": kind,
                               "error": STATE["last_error"] or "구글 연결이 필요합니다"})
        try:
            data = base64.b64decode(reqj.get("dataB64") or "")
        except Exception:
            return self._json({"status": 0, "error": "데이터를 읽을 수 없습니다"})
        headers = reqj.get("headers") or {}
        # v1.3.8 — 기존 파일 덮어쓰기는 PATCH(files.update)다. 화면이 보낸 방식을 그대로 전달한다.
        method = str(reqj.get("method") or "POST").upper()
        if method not in ("POST", "PATCH", "PUT"):
            return self._json({"status": 0, "error": "허용되지 않은 업로드 방식: %s" % method})
        try:
            code, payload = self._do_google(url, method, data, headers, token, False)
            return self._json({"status": code, "body": payload})
        except Exception as e:
            return self._json({"status": 0, "error": "%s: %s" % (type(e).__name__, e)})

    def _mock_google(self, url, method, data, as_base64, headers=None):
        p = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(p.query)
        if "/upload/drive/v3/files" in p.path:
            boundary = ""
            for k, v in (headers or {}).items():
                if str(k).lower() == "content-type":
                    boundary = str(v).split("boundary=")[-1]
            meta, content = {}, b""
            raw = data or b""
            if boundary:
                parts = [pt for pt in raw.split(("--" + boundary).encode())
                         if b"\r\n\r\n" in pt]
                for idx, part in enumerate(parts):
                    head, body = part.split(b"\r\n\r\n", 1)
                    if idx == 0:
                        try:
                            meta = json.loads(body.strip().decode("utf-8"))
                        except Exception:
                            meta = {}
                    else:
                        content = body[:-2] if body.endswith(b"\r\n") else body
                        break
            fid = None
            m = re.search(r"/files/([^/?]+)", p.path)
            path_id = m.group(1) if m else ""
            if path_id:
                # 기존 파일 덮어쓰기 — 실제 구글 드라이브(v3)는 PATCH(files.update) 만 받는다.
                # POST 로 오면 405 로 되돌려서, 화면 쪽이 다시 POST 로 돌아가면 점검에서 잡히게 한다.
                if method not in ("PATCH", "PUT"):
                    return 405, json.dumps({"error": {"code": 405, "message": "Method Not Allowed — files.update needs PATCH"}})
                if path_id not in MOCK["files"]:
                    return 404, json.dumps({"error": {"code": 404, "message": "File not found: %s" % path_id}})
                # PATCH 메타데이터에 parents 를 넣으면 실제로는 400/403 이 난다
                if "parents" in meta:
                    return 400, json.dumps({"error": {"code": 400,
                                                      "message": "The resource body includes fields which are not directly writable."}})
                old = MOCK["files"][path_id]
                if not meta.get("name"):
                    meta["name"] = old.get("name", "")
                meta["parents"] = old.get("parents") or []
                fid = path_id
            else:
                # 새 파일 만들기 — 실제 드라이브처럼 같은 이름이 있어도 새 파일이 하나 더 생긴다
                if method != "POST":
                    return 405, json.dumps({"error": {"code": 405, "message": "Method Not Allowed"}})
            fid = _mock_put(meta.get("name", ""), content, meta.get("mimeType", "application/octet-stream"),
                            meta.get("parents") or [], fid)
            return 200, json.dumps({"id": fid, "name": meta.get("name"),
                                    "modifiedTime": MOCK["files"][fid]["modified"]})
        if "/drive/v3/files/" in p.path:
            fid = p.path.split("/files/")[1]
            f = MOCK["files"].get(fid)
            if not f:
                return 404, ""
            if "alt=media" in p.query:
                if as_base64:
                    return 200, {"status": 200, "base64": base64.b64encode(f["data"]).decode("ascii")}
                return 200, f["data"].decode("utf-8", "replace")
            return 200, json.dumps({"id": fid, "name": f["name"], "modifiedTime": f["modified"],
                                    "size": str(len(f["data"]))})
        if "/drive/v3/files" in p.path:
            if method == "POST":
                try:
                    meta = json.loads((data or b"{}").decode("utf-8"))
                except Exception:
                    meta = {}
                fid = _mock_put(meta.get("name", ""), b"", meta.get("mimeType", ""), meta.get("parents") or [])
                return 200, json.dumps({"id": fid, "name": meta.get("name")})
            return 200, json.dumps({"files": _mock_find(qs.get("q", [""])[0])})
        return 404, ""

    def _do_google(self, url, method, data, headers, token, as_base64):
        if MOCK["on"]:
            return self._mock_google(url, method, data, as_base64, headers)
        req = urllib.request.Request(url, data=data, method=method)
        for k, v in (headers or {}).items():
            if v:
                req.add_header(str(k), str(v))
        req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                raw = resp.read()
                code = resp.status
        except urllib.error.HTTPError as e:
            raw = e.read() or b""
            code = e.code
        if as_base64:
            return code, {"status": code, "base64": base64.b64encode(raw).decode("ascii")}
        return code, raw.decode("utf-8", "replace")

    # --- OAuth
    def _oauth_start(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            reqj = {}
        cid = str(reqj.get("clientId") or STATE["client_id"] or "").strip()
        if MOCK["on"]:
            MOCK["connected"] = True
            STATE["client_id"] = cid or "mock-client"
            token_save({"access_token": "mock", "refresh_token": "mock", "expires_at": time.time() + 9999,
                        "email": "mock@gmail.com", "client_id": STATE["client_id"]})
            return self._json({"ok": True, "url": "about:blank"})
        if not cid:
            return self._json({"ok": False, "error": "클라이언트 ID가 없습니다"})
        STATE["client_id"] = cid
        if reqj.get("clientSecret") is not None:
            STATE["client_secret"] = str(reqj.get("clientSecret") or "").strip()
        save_config()
        verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode().rstrip("=")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        state = base64.urlsafe_b64encode(secrets.token_bytes(12)).decode().rstrip("=")
        redirect = "http://127.0.0.1:%d/oauth2callback" % STATE["port"]
        STATE["pending"] = {"state": state, "verifier": verifier, "redirect": redirect}
        STATE["last_error"] = ""
        STATE["last_error_kind"] = ""
        q = {
            "client_id": cid,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": SCOPE,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
            # include_granted_scopes 는 넣지 않는다 (v1.5.6b) — 같은 OAuth 클라이언트로 이미 승인된
            # youtube.upload 까지 함께 요청되어 구글이 400 invalid_request 로 막는다.
            "state": state,
        }
        # 데스크톱 앱이라도 '승인 화면' 주소에는 client_secret 을 넣으면 안 된다
        # (Parameter not allowed for this message type: client_secret) — 토큰 교환 때만 쓴다.
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)
        return self._json({"ok": True, "url": url})

    def _oauth_config(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"ok": False})
        if reqj.get("clientId") is not None:
            STATE["client_id"] = str(reqj.get("clientId") or "").strip()
        if reqj.get("clientSecret") is not None:
            STATE["client_secret"] = str(reqj.get("clientSecret") or "").strip()
        save_config()
        return self._json({"ok": True, "clientId": STATE["client_id"]})

    def _oauth_disconnect(self):
        t = token_load()
        tok = t.get("refresh_token") or t.get("access_token")
        if tok:
            try:
                body = urllib.parse.urlencode({"token": tok}).encode()
                req = urllib.request.Request("https://oauth2.googleapis.com/revoke", data=body, method="POST")
                req.add_header("Content-Type", "application/x-www-form-urlencoded")
                urllib.request.urlopen(req, timeout=10).read()
            except Exception:
                pass
        try:
            os.remove(TOKEN_PATH)
        except Exception:
            pass
        STATE["last_error"] = ""
        STATE["last_error_kind"] = ""
        return self._json({"ok": True})

    def _oauth_callback(self, query):
        params = urllib.parse.parse_qs(query)
        code = (params.get("code") or [""])[0]
        state = (params.get("state") or [""])[0]
        err = (params.get("error") or [""])[0]
        pending = STATE["pending"] or {}
        if err or not code or state != pending.get("state"):
            STATE["last_error"] = "연결이 취소되었습니다" if not err else err
            STATE["last_error_kind"] = "canceled"
            return self._send(200, self._page("연결하지 못했습니다", "다이어리 창에서 다시 연결해 주세요.", False),
                              "text/html; charset=utf-8")
        try:
            post = {
                "client_id": STATE["client_id"],
                "code": code,
                "code_verifier": pending.get("verifier", ""),
                "grant_type": "authorization_code",
                "redirect_uri": pending.get("redirect", ""),
            }
            if STATE["client_secret"]:
                post["client_secret"] = STATE["client_secret"]
            j = token_post(post)
            access = j.get("access_token")
            if not access:
                raise RuntimeError(j.get("error_description") or "토큰을 받지 못했습니다")
            t = {
                "access_token": access,
                "refresh_token": j.get("refresh_token", ""),
                "expires_at": time.time() + float(j.get("expires_in") or 3500),
                "email": fetch_email(access),
                "client_id": STATE["client_id"],
            }
            token_save(t)
            STATE["last_error"] = ""
            STATE["last_error_kind"] = ""
            STATE["pending"] = None
            return self._send(200, self._page("연결되었습니다", "이 창을 닫고 다이어리로 돌아가세요. 잠시 뒤 저절로 닫힙니다.", True),
                              "text/html; charset=utf-8")
        except Exception as e:
            STATE["last_error"] = "연결 실패: %s" % e
            STATE["last_error_kind"] = "client" if "invalid_client" in str(e) else "expired"
            return self._send(200, self._page("연결하지 못했습니다", str(e), False), "text/html; charset=utf-8")

    def _page(self, title, desc, ok):
        color = "#2F6B63" if ok else "#B4482F"
        icon = "🌿" if ok else "😕"
        auto = "<script>setTimeout(function(){window.close()},1600)</script>" if ok else ""
        return """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<title>%s</title></head>
<body style="margin:0;font-family:'Malgun Gothic','Noto Sans KR',sans-serif;background:#FBF6EC;color:#2F2A23;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center">
<div style="padding:30px 24px;border-radius:18px;background:#FFFDF8;border:1px solid #E4D9C4;box-shadow:0 12px 30px -18px rgba(60,45,25,.5);max-width:340px">
<div style="font-size:36px">%s</div><h2 style="margin:8px 0 10px;font-size:19px;color:%s">%s</h2>
<p style="margin:0;font-size:13px;line-height:1.6;color:#6B6153">%s</p></div>%s</body></html>""" % (
            title, icon, color, title, desc, auto)

    # --- 로컬 JSON 사본
    def _local_backup(self):
        try:
            reqj = json.loads(self._body().decode("utf-8") or "{}")
        except Exception:
            return self._json({"ok": False, "error": "요청을 읽을 수 없습니다"})
        text = reqj.get("json") or ""
        if not text:
            return self._json({"ok": False, "error": "내용이 비어 있습니다"})
        os.makedirs(DATA, exist_ok=True)
        tmp = BACKUP_PATH + ".tmp"
        try:
            if os.path.exists(BACKUP_PATH):
                try:
                    with open(BACKUP_PATH, "rb") as src, open(BACKUP_PATH + ".bak", "wb") as dst:
                        dst.write(src.read())
                except Exception:
                    pass
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, BACKUP_PATH)
        except Exception as e:
            return self._json({"ok": False, "error": str(e)})
        return self._json({"ok": True, "days": reqj.get("days"), "photos": reqj.get("photos"),
                           "bytes": len(text.encode("utf-8"))})


def _mock_find(query):
    """아주 단순한 드라이브 검색 — 점검용"""
    q = urllib.parse.unquote(query or "")
    out = []
    for f in MOCK["files"].values():
        ok = True
        if "name = '" in q:
            ok = ok and f["name"] == q.split("name = '")[1].split("'")[0]
        if "mimeType = '" in q:
            ok = ok and f["mime"] == q.split("mimeType = '")[1].split("'")[0]
        if " in parents" in q and "' in parents" in q:
            pid = q.split("'")[1]
            ok = ok and pid in (f.get("parents") or [])
        if ok:
            out.append({"id": f["id"], "name": f["name"], "mimeType": f["mime"],
                        "modifiedTime": f["modified"], "size": str(len(f["data"]))})
    return out


def _mock_put(name, data, mime, parents, file_id=None):
    if file_id and file_id in MOCK["files"]:
        f = MOCK["files"][file_id]
        f["data"] = data
        f["modified"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return file_id
    MOCK["seq"] += 1
    fid = "mock%04d" % MOCK["seq"]
    MOCK["files"][fid] = {"id": fid, "name": name, "data": data, "mime": mime,
                          "parents": parents or [],
                          "modified": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    return fid


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def port_in_use(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def existing_instance(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/info" % port, timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "nurungji-diary-pc"
    except Exception:
        return False


def open_app_window(url):
    """Edge → Chrome → 기본 브라우저 순서로 '앱 모드'(주소창 없는 창)로 연다."""
    browsers = [
        [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
        [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
         r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"],
    ]
    for group in browsers:
        for exe in group:
            if os.path.exists(exe):
                try:
                    subprocess.Popen([exe, "--app=" + url, "--window-size=1440,940",
                                      "--user-data-dir=" + os.path.join(DATA, "브라우저프로필")])
                    return True
                except Exception:
                    continue
    try:
        os.startfile(url)      # 기본 브라우저
        return True
    except Exception:
        return False


def main():
    load_config()
    if "--mock" in sys.argv:
        MOCK["on"] = True
    for i, a in enumerate(sys.argv):
        if a == "--port" and i + 1 < len(sys.argv):
            try:
                STATE["port"] = int(sys.argv[i + 1])
            except Exception:
                pass
    port = STATE["port"]
    if port_in_use(port):
        if existing_instance(port):
            print("이미 실행 중입니다 — 창을 엽니다.")
            open_app_window("http://127.0.0.1:%d/" % port)
            return
        for alt in range(port + 1, port + 10):
            if not port_in_use(alt):
                port = alt
                break
        STATE["port"] = port
        save_config()
    os.makedirs(DATA, exist_ok=True)
    url = "http://127.0.0.1:%d/" % port
    print("=" * 56)
    print("  누룽지 다이어리 · Windows PC  v%s" % APP_VERSION)
    print("  주소 : %s" % url)
    print("  데이터 : %s" % DATA)
    print("  이 창을 닫으면 다이어리가 꺼집니다 (최소화는 괜찮아요).")
    print("=" * 56)
    httpd = Server(("127.0.0.1", port), Handler)
    if "--no-open" not in sys.argv:
        threading.Timer(0.8, lambda: open_app_window(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
