#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🌐 아이패드·웹 구글 드라이브 승인·동기화 점검 (Playwright + 가짜 드라이브)

    python3 tools/test_web_oauth.py

웹(iPad Safari)에서는 네이티브 브리지도 PC 로컬 서버도 없으므로 브라우저가 구글에 직접 묻는다.
이 테스트는 accounts.google.com 대신 돌아온 주소(#access_token=…)를 그대로 열어 보고,
www.googleapis.com 요청은 가짜 드라이브가 받아 준다. 실제 구글 계정은 쓰지 않는다.

확인하는 것 (v1.5.0)
  1. 승인하고 돌아오면 토큰을 localStorage 에 두고 주소의 #토큰을 지운다 · 이메일 표시 · 바로 동기화
  2. 첫 동기화는 POST(새 파일), 두 번째는 PATCH(같은 파일 갱신) — v1.3.8 회귀 방지
  3. 사진도 올리고(POST upload) · 지운 사진은 다시 받는다(GET alt=media)
  4. 승인이 만료되면(401) 토큰을 지우고 다시 승인 안내를 띄우며 자동 동기화를 멈춘다
  5. drive.file 로는 다른 기기가 만든 동기화 폴더가 보이지 않을 때 — 빈 폴더를 또 만들지 않고
     '드라이브 전체 보기'로 바꾸라는 안내를 띄운다 / 전체 권한이면 그 폴더를 그대로 쓴다
  6. 승인 취소(error=access_denied) · 연결 해제
"""
import functools
import http.server
import json
import os
import pathlib
import socketserver
import sys
import threading
import time
import urllib.parse

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run" / "web"
PORT = 8963
HOST = "diary.test"
BASE = "http://%s:%d/" % (HOST, PORT)

sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402

# v1.7.0 — 동기화 기본 방식이 GitHub 이 되었다. 이 점검은 구글 드라이브(웹 승인) 길을 보므로
# 앱이 뜨기 전에 방식을 drive 로 맞춰 둔다 (모든 페이지·모든 이동에 적용된다).
FIXED_DATE = FIXED_DATE + """
try {
  var k = 'nurungji.sync.v1';
  var s = JSON.parse(localStorage.getItem(k) || '{}');
  s.provider = 'drive';
  localStorage.setItem(k, JSON.stringify(s));
} catch (e) {}
"""

FOLDER = "누룽지 다이어리 동기화"
SYNC_NAME = "nurungji_diary_sync.json"
CLIENT_ID = "test-web-client.apps.googleusercontent.com"

CORS = {
    "access-control-allow-origin": "*",
    "access-control-allow-headers": "authorization, content-type",
    "access-control-allow-methods": "GET, POST, PATCH, DELETE, OPTIONS",
}


class FakeDrive:
    """구글 드라이브 v3 의 필요한 부분만 흉내 낸다."""

    def __init__(self, scope="file"):
        self.folders = {}        # id -> {name, foreign}
        self.files = {}          # id -> {name, parents, content, mtime}
        self.seq = 0
        self.scope = scope       # 'file' = drive.file (앱이 만든 것만) / 'full' = drive
        self.force_401 = False
        self.email = "ju78young@gmail.com"
        self.posts = 0
        self.patches = 0
        self.downloads = 0
        self.uploads = 0
        self.log = []

    # ---- 도우미 ----
    def new_id(self, pre):
        self.seq += 1
        return "%s%03d" % (pre, self.seq)

    def add_folder(self, name=FOLDER, foreign=False):
        fid = self.new_id("fold")
        self.folders[fid] = {"name": name, "foreign": foreign}
        return fid

    def add_sync_file(self, folder_id, obj):
        fid = self.new_id("file")
        self.files[fid] = {"name": SYNC_NAME, "parents": folder_id,
                           "content": json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                           "mtime": "2026-12-06T00:00:00.000Z"}
        return fid

    def visible_folders(self):
        return [(k, v) for k, v in self.folders.items() if self.scope == "full" or not v["foreign"]]

    def sync_file(self):
        for k, v in self.files.items():
            if v["name"] == SYNC_NAME:
                return k, v
        return None, None

    def list_json(self, f, parent=None):
        item = {"id": f["id"], "name": f["name"], "modifiedTime": f.get("mtime", "2026-12-06T00:00:00.000Z"),
                "mimeType": f.get("mime", "application/octet-stream")}
        if f.get("size") is not None:
            item["size"] = str(f["size"])
        return item

    # ---- 라우팅 ----
    def handle(self, route):
        req = route.request
        method = req.method
        url = urllib.parse.urlparse(req.url)
        q = urllib.parse.parse_qs(url.query)
        path = url.path
        self.log.append((method, path))

        if method == "OPTIONS":
            return route.fulfill(status=204, headers=CORS, body=b"")

        if self.force_401:
            return route.fulfill(status=401, headers=dict(CORS, **{"content-type": "application/json"}),
                                 body=json.dumps({"error": "invalid_token"}).encode())

        auth = req.header_value("authorization") or ""
        if not auth.startswith("Bearer "):
            return route.fulfill(status=401, headers=dict(CORS, **{"content-type": "application/json"}),
                                 body=b'{"error":"missing_token"}')

        # 이메일
        if path == "/oauth2/v3/userinfo":
            return self._json(route, {"email": self.email, "email_verified": True})

        # 목록
        if path == "/drive/v3/files" and method == "GET":
            query = (q.get("q") or [""])[0]
            if "in parents" in query:
                folder_id = query.split("'")[1]
                items = [self.list_json({"id": k, **v}) for k, v in self.files.items()
                         if v["parents"] == folder_id]
                return self._json(route, {"files": items})
            if "folder" in query:
                items = [self.list_json({"id": k, "name": v["name"],
                                         "mime": "application/vnd.google-apps.folder"})
                         for k, v in self.visible_folders()]
                return self._json(route, {"files": items})
            return self._json(route, {"files": []})

        # 파일 만들기/수정 (multipart 업로드)
        if path == "/upload/drive/v3/files" and method == "POST":
            meta, content = self._multipart(req)
            self.uploads += 1
            fid = self.new_id("file")
            self.files[fid] = {"name": meta.get("name", "?"), "parents": (meta.get("parents") or [""])[0],
                               "content": content, "mtime": "2026-12-06T00:01:00.000Z",
                               "size": len(content)}
            self.posts += 1
            return self._json(route, {"id": fid, "name": meta.get("name"),
                                      "modifiedTime": self.files[fid]["mtime"], "size": str(len(content))})

        if path.startswith("/upload/drive/v3/files/") and method == "PATCH":
            fid = path.rsplit("/", 1)[1]
            meta, content = self._multipart(req)
            self.uploads += 1
            if fid not in self.files:
                return route.fulfill(status=404, headers=dict(CORS, **{"content-type": "application/json"}),
                                     body=b'{"error":"notFound"}')
            self.files[fid]["content"] = content
            self.files[fid]["mtime"] = "2026-12-06T00:%02d:00.000Z" % (len(self.log) % 60)
            self.files[fid]["size"] = len(content)
            self.patches += 1
            return self._json(route, {"id": fid, "name": self.files[fid]["name"],
                                      "modifiedTime": self.files[fid]["mtime"], "size": str(len(content))})

        # 폴더 만들기 (JSON)
        if path == "/drive/v3/files" and method == "POST":
            body = json.loads((req.post_data or "{}"))
            fid = self.new_id("fold")
            self.folders[fid] = {"name": body.get("name", "?"), "foreign": False}
            self.posts += 1
            return self._json(route, {"id": fid, "name": body.get("name")})

        # 내려받기 (본문) / 정보
        if path.startswith("/drive/v3/files/"):
            fid = path.rsplit("/", 1)[1]
            if fid in self.files and "alt=media" in (url.query or ""):
                self.downloads += 1
                return route.fulfill(status=200, headers=dict(CORS, **{"content-type": "application/octet-stream"}),
                                     body=self.files[fid]["content"])
            if fid in self.files:
                return self._json(route, self.list_json({"id": fid, **self.files[fid]}))
            return route.fulfill(status=404, headers=dict(CORS, **{"content-type": "application/json"}),
                                 body=b'{"error":"notFound"}')

        return route.fulfill(status=404, headers=dict(CORS, **{"content-type": "application/json"}),
                             body=b'{"error":"unhandled"}')

    def _json(self, route, obj):
        return route.fulfill(status=200, headers=dict(CORS, **{"content-type": "application/json"}),
                             body=json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _multipart(self, req):
        data = req.post_data_buffer or b""
        ctype = req.header_value("content-type") or ""
        boundary = ""
        for part in ctype.split(";"):
            part = part.strip()
            if part.startswith("boundary="):
                boundary = part.split("=", 1)[1].strip('"')
        if not boundary:
            return {}, data
        sep = b"--" + boundary.encode()
        meta, content = {}, b""
        parts = []
        for chunk in data.split(sep)[1:]:
            if chunk.startswith(b"--"):
                break
            chunk = chunk[2:] if chunk.startswith(b"\r\n") else chunk
            head, _, rest = chunk.partition(b"\r\n\r\n")
            body = rest[:-2] if rest.endswith(b"\r\n") else rest
            parts.append((head, body))
        # 첫 칸은 늘 메타데이터(JSON), 둘째 칸이 파일 내용 — 내용 자체가 JSON 일 수 있어
        # Content-Type 으로 가르면 동기화 파일을 메타로 잘못 읽는다 (고친 이유)
        if parts:
            try:
                meta = json.loads(parts[0][1].decode("utf-8"))
            except Exception:
                meta = {}
        if len(parts) > 1:
            content = parts[1][1]
        return meta, content


class Checker:
    def __init__(self):
        self.fail = []

    def ok(self, cond, name, detail=""):
        print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  — %s" % (detail,)))
        if not cond:
            self.fail.append(name)

    def done(self):
        print()
        if self.fail:
            print("실패 %d건: %s" % (len(self.fail), ", ".join(self.fail)))
            return 1
        print("모두 통과")
        return 0


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


SETTINGS_JS = r"""cfg => {
  const s = JSON.parse(localStorage.getItem('nurungji.sync.v1') || '{}');
  Object.assign(s, cfg, {auto: true});
  localStorage.setItem('nurungji.sync.v1', JSON.stringify(s));
}"""

WEB_TOKEN_JS = r"""t => {
  localStorage.setItem('nurungji.sync.web.v1', JSON.stringify(
    {token: t, expiresAt: Date.now() + 3300000, email: '', scope: '', at: Date.now()}));
}"""


def wait_for(page, fn, timeout=15.0, gap=300):
    """조건이 될 때까지 기다린다 — 기다리는 동안 page.wait_for_timeout 으로
       가짜 드라이브(라우트 처리기)가 응답할 틈을 준다."""
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        page.wait_for_timeout(gap)
    return fn()


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(parents=True, exist_ok=True)
    c = Checker()
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--host-resolver-rules=MAP %s 127.0.0.1" % HOST])

            # ================= 0. 웹 기본 클라이언트 ID (v1.5.3) =================
            print("\n0. 웹 기본 클라이언트 ID — 붙여넣기 없이 바로 [연결]")
            ctx0 = browser.new_context(viewport={"width": 768, "height": 1024}, device_scale_factor=2,
                                       has_touch=True, locale="ko-KR")
            seen = []
            ctx0.route("https://accounts.google.com/**",
                       lambda route: (seen.append(route.request.url),
                                      route.fulfill(status=200, content_type="text/html",
                                                    body="<html><body>구글 승인 화면(가짜)</body></html>")))
            page0 = ctx0.new_page()
            page0.add_init_script(FIXED_DATE)
            page0.goto(BASE + "index.html", wait_until="load")
            page0.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page0.evaluate("() => document.querySelector('#settingsBtn').click()")
            page0.wait_for_timeout(600)
            fb = page0.evaluate("""() => ({
              val: (document.querySelector('#syncClientId') || {}).value || '',
              open: !!(document.querySelector('#syncClientBox') || {}).open,
              label: (document.querySelector('#syncConnect') || {}).textContent || '',
              note: (document.querySelector('#syncCfgNote') || {}).textContent || ''
            })""")
            c.ok(fb["val"].endswith("apps.googleusercontent.com") and len(fb["val"]) > 30,
                 "설정 칸에 웹 기본 클라이언트 ID 가 채워져 있다", fb["val"][:40])
            c.ok(not fb["open"], "고급 칸을 펼치지 않아도 된다 (기본값이 있으므로 접힌 채)")
            c.ok("연결" in fb["label"], "[연결 (구글 승인)] 단추가 그대로", fb["label"])
            page0.evaluate("() => document.querySelector('#syncConnect').click()")
            wait_for(page0, lambda: bool(seen), 6)
            c.ok(bool(seen) and "client_id=334647469588-vfe043fg5fpkh6knao2g0sofndepam5b" in seen[0],
                 "누르면 기본 ID 로 구글 승인 주소를 연다", (seen[0][:90] if seen else "이동 없음"))

            # 붙여넣는 즉시(input) 이 브라우저에 남는다 — blur/change 를 기다리지 않는다
            page1 = ctx0.new_page()
            page1.add_init_script(FIXED_DATE)
            page1.goto(BASE + "index.html", wait_until="load")
            page1.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page1.evaluate("() => document.querySelector('#settingsBtn').click()")
            page1.wait_for_timeout(500)
            # 고급 칸(details)을 펼쳐야 입력칸이 보인다 — 다른 ID 로 바꾸는 사람이 하는 그대로
            page1.evaluate("() => { const d = document.querySelector('#syncClientBox'); if (d) d.open = true; }")
            page1.wait_for_timeout(200)
            page1.fill("#syncClientId", "typed-client.apps.googleusercontent.com")
            page1.wait_for_timeout(250)
            kept = page1.evaluate("() => (JSON.parse(localStorage.getItem('nurungji.sync.v1') || '{}').clientId) || ''")
            c.ok(kept == "typed-client.apps.googleusercontent.com",
                 "클라이언트 ID 를 입력하는 즉시 localStorage 에 저장된다", kept)
            page1.reload(wait_until="load")
            page1.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page1.evaluate("() => document.querySelector('#settingsBtn').click()")
            page1.wait_for_timeout(500)
            again = page1.evaluate("() => (document.querySelector('#syncClientId') || {}).value || ''")
            c.ok(again == "typed-client.apps.googleusercontent.com",
                 "다시 열어도 입력한 ID 가 그대로 남는다", again)
            ctx0.close()

            # ================= 1~3. 승인하고 돌아오기 · 동기화 · 사진 =================
            print("\n1. 승인하고 돌아오기 (아이패드 768×1024)")
            drive = FakeDrive(scope="full")
            ctx = browser.new_context(viewport={"width": 768, "height": 1024}, device_scale_factor=2,
                                      has_touch=True, locale="ko-KR")
            ctx.route("https://www.googleapis.com/**", drive.handle)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(FIXED_DATE)
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(SEED)
            page.wait_for_timeout(300)
            page.evaluate(SETTINGS_JS, {"clientId": CLIENT_ID, "webScope": "full", "auto": True})

            # 승인 화면에서 돌아온 주소를 그대로 연다 (state 는 미리 넣어 둔다)
            page.evaluate("""() => localStorage.setItem('nurungji.sync.web.pending',
              JSON.stringify({state: 'w-test-1', at: Date.now(), clientId: 'test', scope: 'file'}))""")
            # 같은 주소에 #만 붙이면 페이지가 다시 열리지 않는다 — 실제 구글 승인은 새 문서로 돌아오므로 ?r=1 로 새로 연다
            page.goto(BASE + "index.html?r=1#access_token=tok-A&expires_in=3600&token_type=Bearer&state=w-test-1",
                      wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            got = wait_for(page, lambda: drive.sync_file()[0])
            page.wait_for_timeout(600)

            st = page.evaluate("""() => ({
              hash: location.hash,
              token: (JSON.parse(localStorage.getItem('nurungji.sync.web.v1') || '{}').token) || '',
              email: (JSON.parse(localStorage.getItem('nurungji.sync.v1') || '{}').email) || '',
              connected: NurungjiSync.isConnected(),
              state: (document.querySelector('#syncState') || {}).textContent || '',
              syncInfo: (document.querySelector('#syncInfo') || {}).textContent || ''
            })""")
            c.ok(st["token"] == "tok-A", "토큰을 localStorage 에 저장", st["token"])
            c.ok(st["hash"] == "", "주소창의 #토큰을 지운다", st["hash"])
            c.ok(st["connected"], "연결됨으로 바뀐다")
            c.ok(st["email"] == drive.email, "구글 계정 이메일 표시", st["email"])
            c.ok(st["state"] == "연결됨", "동기화 카드 '연결됨'", st["state"])
            c.ok(bool(got), "드라이브에 동기화 파일을 만든다", str(list(drive.files.keys())))
            folder_id = next(iter(drive.folders), "")
            c.ok(bool(folder_id) and drive.folders[folder_id]["name"] == FOLDER,
                 "'누룽지 다이어리 동기화' 폴더를 만든다", str(drive.folders))
            obj = json.loads(drive.files[got]["content"].decode("utf-8")) if got else {}
            c.ok(any(d.get("date") == "2026-11-30" for d in obj.get("days", [])),
                 "이 기기 기록이 파일에 담겼다", str([d.get("date") for d in obj.get("days", [])][:3]))
            c.ok(not errors, "스크립트 오류 없음", str(errors[:2]))
            page.screenshot(path=str(SHOT / "web_oauth_connected.png"))

            # ---- 사진 올리기 ----
            print("\n2. 사진 올리기 · 받기")
            page.evaluate("""async () => {
              const db = await new Promise((res, rej) => { const q = indexedDB.open('nurungji-diary');
                q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
              const cv = document.createElement('canvas'); cv.width = 400; cv.height = 300;
              const g = cv.getContext('2d'); g.fillStyle = '#ecd'; g.fillRect(0, 0, 400, 300);
              g.fillStyle = '#233'; g.font = '30px sans-serif'; g.fillText('사진', 20, 60);
              const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', 0.8));
              const t = db.transaction(['days', 'photos'], 'readwrite');
              t.objectStore('photos').put({id: 'p-web-1', day: '2026-12-01', cat: 'day', blob,
                thumb: blob, w: 400, h: 300, ts: Date.now()});
              const q = t.objectStore('days').get('2026-12-01');
              q.onsuccess = () => { const d = q.result;
                d.photos = (d.photos || []).concat([{id: 'p-web-1', w: 400, h: 300, ts: Date.now()}]);
                d.updatedAt = Date.now(); t.objectStore('days').put(d); };
              await new Promise(r => { t.oncomplete = r; });
              db.close(); return true;
            }""")
            page.evaluate("() => NurungjiSync.sync({silent: true})")
            up = wait_for(page, lambda: any(v["name"].startswith("nurungji_photo_p-web-1") for v in drive.files.values()))
            c.ok(bool(up), "사진을 드라이브에 올린다 (POST upload)",
                 str([v["name"] for v in drive.files.values()]))

            # 이 기기 사진을 지우면 다음 동기화에서 드라이브에서 다시 받는다
            page.evaluate("""async () => {
              const db = await new Promise((res, rej) => { const q = indexedDB.open('nurungji-diary');
                q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
              await new Promise(r => { const t = db.transaction('photos', 'readwrite');
                t.objectStore('photos').delete('p-web-1'); t.oncomplete = r; });
              db.close(); return true;
            }""")
            page.evaluate("() => NurungjiSync.sync({silent: true})")
            got_photo = wait_for(page, lambda: page.evaluate("""async () => {
              const db = await new Promise(res => { const q = indexedDB.open('nurungji-diary');
                q.onsuccess = () => res(q.result); }); 
              const r = await new Promise(res => { const q = db.transaction('photos').objectStore('photos').get('p-web-1');
                q.onsuccess = () => res(q.result || null); });
              db.close(); return !!(r && r.blob); }"""))
            c.ok(bool(got_photo), "지운 사진을 드라이브에서 다시 받는다 (GET alt=media)",
                 "downloads=%d" % drive.downloads)

            # ---- 같은 파일을 PATCH 로 갱신 ----
            print("\n3. 두 번째 동기화는 같은 파일을 PATCH 로 갱신")
            before_files = len(drive.files)
            page.evaluate("""async () => {
              const db = await new Promise(res => { const q = indexedDB.open('nurungji-diary');
                q.onsuccess = () => res(q.result); });
              await new Promise(r => { const t = db.transaction('days', 'readwrite');
                const q = t.objectStore('days').get('2026-12-02');
                q.onsuccess = () => { const d = q.result; d.memo = (d.memo || '') + ' 웹에서 고친 줄';
                  d.updatedAt = Date.now(); t.objectStore('days').put(d); };
                t.oncomplete = r; });
              db.close(); return true;
            }""")
            posts_before, patches_before = drive.posts, drive.patches
            page.evaluate("() => NurungjiSync.sync({silent: true})")
            wait_for(page, lambda: drive.patches > patches_before)
            page.wait_for_timeout(500)
            c.ok(drive.patches > patches_before, "PATCH 로 갱신한다", "patches=%d" % drive.patches)
            sync_id, sync_rec = drive.sync_file()
            obj2 = json.loads(sync_rec["content"].decode("utf-8"))
            day2 = [d for d in obj2.get("days", []) if d.get("date") == "2026-12-02"]
            c.ok(day2 and "웹에서 고친 줄" in (day2[0].get("memo") or ""), "고친 내용이 드라이브에 반영",
                 str(day2[:1])[:120])
            c.ok(len([v for v in drive.files.values() if v["name"] == SYNC_NAME]) == 1,
                 "동기화 파일은 하나만 남는다")
            c.ok(len(drive.folders) == 1, "폴더도 하나만", str(drive.folders))
            ctx.close()

            # ================= 4. 만료(401) =================
            print("\n4. 승인이 만료되면 다시 승인 안내")
            drive = FakeDrive(scope="full")
            folder = drive.add_folder()
            drive.add_sync_file(folder, {"days": [], "months": [], "memos": []})
            ctx = browser.new_context(viewport={"width": 768, "height": 1024}, has_touch=True)
            ctx.route("https://www.googleapis.com/**", drive.handle)
            page = ctx.new_page()
            page.add_init_script(FIXED_DATE)
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(SETTINGS_JS, {"clientId": CLIENT_ID, "webScope": "full", "auto": True})
            page.evaluate(WEB_TOKEN_JS, "tok-old")
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(800)
            drive.force_401 = True
            page.evaluate("() => NurungjiSync.sync({silent: true})")
            page.wait_for_timeout(1200)
            st = page.evaluate("""() => ({
              token: (JSON.parse(localStorage.getItem('nurungji.sync.web.v1') || '{}').token) || '',
              connected: NurungjiSync.isConnected(),
              state: (document.querySelector('#syncState') || {}).textContent || '',
              info: (document.querySelector('#syncInfo') || {}).textContent || '',
              connect: (document.querySelector('#syncConnect') || {}).textContent || ''
            })""")
            c.ok(st["token"] == "", "만료된 토큰을 지운다", st["token"])
            c.ok(not st["connected"], "연결 안 됨으로 바뀐다")
            c.ok(("만료" in st["info"]) or ("다시 승인" in st["info"]), "재승인 안내가 뜬다", st["info"])
            # v1.5.9 — 승인이 만료되면 단추가 '다시 연결'로 바뀐다 (사용자가 바로 눌러 풀 수 있게)
            c.ok(st["connect"] in ("연결 (구글 승인)", "다시 연결"), "단추가 다시 연결할 수 있는 이름", st["connect"])
            page.screenshot(path=str(SHOT / "web_oauth_expired.png"))
            ctx.close()

            # ================= 5. drive.file 로는 다른 기기 폴더가 안 보일 때 =================
            print("\n5. 드라이브 전체 보기 전환 안내")
            drive = FakeDrive(scope="file")
            fid = drive.add_folder(foreign=True)          # 폰·PC 가 만든 폴더
            drive.add_sync_file(fid, {"days": [{"date": "2026-11-30", "memo": "폰에서 쓴 날",
                                                "updatedAt": 1700000000000}], "months": [], "memos": []})
            ctx = browser.new_context(viewport={"width": 768, "height": 1024}, has_touch=True)
            ctx.route("https://www.googleapis.com/**", drive.handle)
            page = ctx.new_page()
            page.add_init_script(FIXED_DATE)
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(SETTINGS_JS, {"clientId": CLIENT_ID, "webScope": "file", "auto": False})
            page.evaluate(WEB_TOKEN_JS, "tok-B")
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(700)
            page.evaluate("() => NurungjiSync.sync({silent: true})")
            page.wait_for_timeout(1200)
            st = page.evaluate("""() => ({
              info: (document.querySelector('#syncInfo') || {}).textContent || '',
              folders: 0
            })""")
            c.ok(len(drive.folders) == 1, "같은 이름의 폴더를 또 만들지 않는다", str(drive.folders))
            c.ok("드라이브 전체 보기" in st["info"], "권한을 바꾸라는 안내를 띄운다", st["info"])

            # v1.5.4 — 안내 판: 원클릭 권한 전환 + '정말 새로 시작할 때만' 새 폴더
            page.evaluate("() => document.querySelector('#settingsBtn').click()")
            page.wait_for_timeout(700)
            gate = page.evaluate("""() => {
              const g = document.querySelector('#syncFolderGate');
              return { exists: !!g, shown: !!g && !g.classList.contains('hidden'),
                       text: g ? g.textContent.replace(/\\s+/g, ' ').trim() : '',
                       fix: !!(g && g.querySelector('#syncScopeFix')),
                       fresh: !!(g && g.querySelector('#syncNewFolder')),
                       fixText: g && g.querySelector('#syncScopeFix') ? g.querySelector('#syncScopeFix').textContent.trim() : '' };
            }""")
            c.ok(gate["exists"] and gate["shown"], "설정 화면에 '기존 동기화 폴더를 찾지 못했습니다' 안내 판이 뜬다",
                 json.dumps(gate, ensure_ascii=False)[:120])
            c.ok("드라이브 전체 보기" in gate["text"] and "기존" in gate["text"],
                 "권한을 '드라이브 전체 보기'로 바꾸라고 안내한다", gate["text"][:70])
            c.ok(gate["fix"] and gate["fresh"] and "드라이브 전체 보기" in gate["fixText"],
                 "원클릭 권한 전환과 '새 폴더 만들기'를 함께 고를 수 있다", gate["fixText"])
            c.ok(len(drive.folders) == 1, "안내만으로는 빈 폴더를 만들지 않는다", str(len(drive.folders)))
            page.screenshot(path=str(SHOT / "web_folder_gate.png"))
            ctx.close()

            # ---- 5-1. 원클릭으로 '드라이브 전체 보기' 로 바꾸고 다시 연결 ----
            print("\n5-1. 원클릭 '드라이브 전체 보기' 전환")
            drive_f = FakeDrive(scope="file")
            drive_f.add_folder(foreign=True)
            auth = []
            ctx_f = browser.new_context(viewport={"width": 768, "height": 1024}, has_touch=True)
            ctx_f.route("https://www.googleapis.com/**", drive_f.handle)
            ctx_f.route("https://accounts.google.com/**",
                        lambda route: (auth.append(route.request.url), route.abort()))
            page_f = ctx_f.new_page()
            page_f.add_init_script(FIXED_DATE)
            page_f.goto(BASE + "index.html", wait_until="load")
            page_f.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page_f.evaluate(SETTINGS_JS, {"clientId": CLIENT_ID, "webScope": "file", "auto": False})
            page_f.evaluate(WEB_TOKEN_JS, "tok-G")
            page_f.reload(wait_until="load")
            page_f.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page_f.wait_for_timeout(600)
            page_f.evaluate("() => NurungjiSync.sync({silent: true})")
            page_f.wait_for_timeout(1200)
            page_f.evaluate("() => document.querySelector('#settingsBtn').click()")
            page_f.wait_for_timeout(700)
            page_f.evaluate("() => document.querySelector('#syncScopeFix').click()")
            wait_for(page_f, lambda: bool(auth), 8)
            url = auth[0] if auth else ""
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            scopes = (qs.get("scope") or [""])[0].split()
            c.ok(url.startswith("https://accounts.google.com/"), "단추를 누르면 구글 승인 화면으로 간다", url[:60])
            c.ok("https://www.googleapis.com/auth/drive" in scopes and
                 "https://www.googleapis.com/auth/drive.file" not in scopes,
                 "승인 주소가 '드라이브 전체 보기(drive)' 권한을 요청한다", " ".join(scopes))
            # 승인 화면으로 넘어간 뒤에는 그 문서에서 localStorage 를 읽을 수 없다 —
            # 같은 브라우저 저장소를 쓰는 새 탭으로 돌아와 확인한다 (앱이 남긴 설정 그대로)
            page_f2 = ctx_f.new_page()
            page_f2.goto(BASE + "index.html", wait_until="load")
            page_f2.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            cfg_f = page_f2.evaluate("() => JSON.parse(localStorage.getItem('nurungji.sync.v1') || '{}')")
            tok_f = page_f2.evaluate("() => JSON.parse(localStorage.getItem('nurungji.sync.web.v1') || '{}')")
            c.ok(cfg_f.get("webScope") == "full", "권한 설정이 '드라이브 전체 보기'로 저장된다", str(cfg_f.get("webScope")))
            c.ok(not cfg_f.get("folderGate"), "권한을 바꾸면 안내 판은 내려간다", str(cfg_f.get("folderGate")))
            c.ok(not tok_f.get("token"), "권한이 바뀌면 예전 승인(1시간 토큰)을 지우고 다시 승인받는다",
                 str(tok_f.get("token"))[:20])
            ctx_f.close()

            # ---- 5-2. '새 폴더 만들기' 는 확인을 받은 뒤에만 ----
            print("\n5-2. '처음부터 — 새 폴더 만들기'")
            drive_n = FakeDrive(scope="file")
            foreign = drive_n.add_folder(foreign=True)
            ctx_n = browser.new_context(viewport={"width": 768, "height": 1024}, has_touch=True)
            ctx_n.route("https://www.googleapis.com/**", drive_n.handle)
            page_n = ctx_n.new_page()
            page_n.add_init_script(FIXED_DATE)
            page_n.goto(BASE + "index.html", wait_until="load")
            page_n.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page_n.evaluate(SETTINGS_JS, {"clientId": CLIENT_ID, "webScope": "file", "auto": False})
            page_n.evaluate(WEB_TOKEN_JS, "tok-H")
            page_n.reload(wait_until="load")
            page_n.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page_n.wait_for_timeout(600)
            page_n.evaluate("() => NurungjiSync.sync({silent: true})")
            page_n.wait_for_timeout(1200)
            page_n.evaluate("() => document.querySelector('#settingsBtn').click()")
            page_n.wait_for_timeout(700)
            c.ok(len(drive_n.folders) == 1, "새 폴더 단추를 누르기 전에는 폴더가 하나뿐", str(len(drive_n.folders)))
            page_n.on("dialog", lambda d: d.accept())
            page_n.evaluate("() => document.querySelector('#syncNewFolder').click()")
            made = wait_for(page_n, lambda: len(drive_n.folders) >= 2, 10)
            c.ok(bool(made), "확인을 받으면 새 폴더를 만든다", str(len(drive_n.folders)))
            new_files = [v for v in drive_n.files.values() if v["name"] == SYNC_NAME]
            c.ok(len(new_files) == 1 and new_files[0]["parents"] != foreign,
                 "새 폴더에 이 웹의 기록을 올린다 (기존 폰·PC 폴더는 그대로)",
                 str([(v["name"], v["parents"]) for v in drive_n.files.values()]))
            c.ok(len([f for f in drive_n.folders.values() if not f["foreign"]]) == 1,
                 "새 폴더는 한 번만 만든다", str(drive_n.folders))
            ctx_n.close()

            # 권한을 '드라이브 전체 보기'로 바꾸고 다시 동기화 → 폰이 만든 기록을 받는다
            ctx = browser.new_context(viewport={"width": 768, "height": 1024}, has_touch=True)
            ctx.route("https://www.googleapis.com/**", drive.handle)
            page = ctx.new_page()
            page.add_init_script(FIXED_DATE)
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(SETTINGS_JS, {"webScope": "full"})
            page.evaluate(WEB_TOKEN_JS, "tok-C")
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(700)
            drive.scope = "full"
            page.evaluate("() => NurungjiSync.sync({silent: true})")
            pulled = wait_for(page, lambda: page.evaluate("""async () => {
              const db = await new Promise(res => { const q = indexedDB.open('nurungji-diary');
                q.onsuccess = () => res(q.result); });
              const d = await new Promise(res => { const q = db.transaction('days').objectStore('days').get('2026-11-30');
                q.onsuccess = () => res(q.result || null); });
              db.close(); return !!(d && (d.memo || '').indexOf('폰에서 쓴 날') >= 0); }"""))
            c.ok(bool(pulled), "전체 권한이면 폰이 쓴 기록을 받아 온다")
            ctx.close()

            # ================= 6. 승인 취소 · 연결 해제 =================
            print("\n6. 승인 취소 · 연결 해제")
            drive = FakeDrive(scope="full")
            ctx = browser.new_context(viewport={"width": 768, "height": 1024}, has_touch=True)
            ctx.route("https://www.googleapis.com/**", drive.handle)
            page = ctx.new_page()
            page.add_init_script(FIXED_DATE)
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(SETTINGS_JS, {"clientId": CLIENT_ID, "auto": True})
            page.evaluate("""() => localStorage.setItem('nurungji.sync.web.pending',
              JSON.stringify({state: 'w-test-2', at: Date.now()}))""")
            page.goto(BASE + "index.html?r=1#error=access_denied&state=w-test-2", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)
            st = page.evaluate("""() => ({
              hash: location.hash,
              token: (JSON.parse(localStorage.getItem('nurungji.sync.web.v1') || '{}').token) || '',
              connected: NurungjiSync.isConnected(),
              info: (document.querySelector('#syncInfo') || {}).textContent || '',
              toast: (document.querySelector('#toast') || {}).textContent || ''
            })""")
            c.ok(st["token"] == "" and not st["connected"], "승인을 취소하면 연결되지 않는다", str(st))
            c.ok("취소" in st["info"] or "취소" in st["toast"], "취소 안내를 띄운다",
                 st["info"] + " / " + st["toast"])
            c.ok(st["hash"] == "", "주소의 오류값을 지운다", st["hash"])

            # 연결 해제
            page.evaluate(WEB_TOKEN_JS, "tok-D")
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate("() => document.querySelector('#settingsBtn').click()")
            page.wait_for_timeout(600)
            page.evaluate("window.confirm = () => true")
            page.evaluate("() => document.querySelector('#syncOffBtn').click()")
            page.wait_for_timeout(800)
            st = page.evaluate("""() => ({
              token: (JSON.parse(localStorage.getItem('nurungji.sync.web.v1') || '{}').token) || '',
              connected: NurungjiSync.isConnected(),
              info: (document.querySelector('#syncInfo') || {}).textContent || ''
            })""")
            c.ok(st["token"] == "" and not st["connected"], "연결 해제로 토큰을 지운다", str(st))
            ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
