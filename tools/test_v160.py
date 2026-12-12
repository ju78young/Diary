#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""📔 v1.6.0 점검 — 자동 업데이트 수정 · 월간 달력 · 버튼 글자(360px)

    python3 tools/test_v160.py

확인하는 것
  A. PC 업데이트 — API 가 막혔을 때(403) 릴리즈 웹 페이지에서 읽기 · 크기(HEAD) 확인
  B. PC 업데이트 — 실제 흐름(내려받기 → 확인 → 도우미): 포터블 · 설치형(설치 실패 시 압축 덮어쓰기)
  C. 월간 달력 — 칸 내용(근무·일정·사진·필기) · 칸 눌러 일간 · 달 넘기기 · 항목 끄기 반영
  D. 폰 360px · 아이패드 · PC — 버튼·탭 글자가 잘리지 않는지 실제로 잰다
  E. 화면 속 업데이트 — 배너 · 진행률 · 설치 권한 뒤 ‘설치 화면 열기’(다시 내려받지 않음)
"""
import functools
import http.server
import json
import os
import pathlib
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DESKTOP = ROOT / "desktop"
SHOT = ROOT / "preview_run" / "v160"

sys.path.insert(0, str(DESKTOP))
import updater  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def versions():
    src = (DESKTOP / "server.py").read_text(encoding="utf-8")
    v = re.search(r'APP_VERSION = "([^"]+)"', src).group(1)
    a, b, c = (int(x) for x in v.split("."))
    return v, "%d.%d.%d" % (a, b, c + 1)


CUR, NEW = versions()


class Checker:
    def __init__(self):
        self.pass_n = 0
        self.fail = []

    def ok(self, cond, name, detail=""):
        if cond:
            self.pass_n += 1
            print("  ✓ " + name)
        else:
            self.fail.append(name + (" — " + detail if detail else ""))
            print("  ✗ " + name + (" — " + detail if detail else ""))
        return cond

    def summary(self):
        total = self.pass_n + len(self.fail)
        print("\n결과: %d/%d 통과" % (self.pass_n, total))
        for f in self.fail:
            print("  실패:", f)
        return len(self.fail) == 0


# ============================================================ 공통 가짜 서버
def make_release_zip(path, marker="new"):
    """포터블 zip 모양 — 안에 '누룽지 다이어리 PC' 폴더 하나"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("누룽지 다이어리 PC/www/app.js", "// %s" % marker)
        z.writestr("누룽지 다이어리 PC/server.py", 'APP_VERSION = "%s"\n' % NEW)
        z.writestr("누룽지 다이어리 PC/config.json", '{"clientSecret":""}')
        z.writestr("누룽지 다이어리 PC/누룽지 다이어리 실행.bat", "echo")
    return path


class Site:
    """가짜 GitHub — API(403 가능) · 릴리즈 페이지 · 내려받기 파일을 한 서버에서"""

    def __init__(self, mode="api", files=None):
        self.mode = mode          # 'api' | 'blocked'
        self.files = files or {}
        self.port = free_port()
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def do_HEAD(self):
                self.do_GET()

            def do_GET(self):
                p = self.path.split("?")[0]
                if p == "/api/release":
                    if outer.mode == "blocked":
                        return self._send(403, json.dumps({"message": "API rate limit exceeded"}).encode(),
                                          "application/json")
                    body = json.dumps(outer.api_payload()).encode()
                    return self._send(200, body, "application/json")
                if p == "/releases/latest":
                    return self._send(302, b"", extra={"Location": "/repo/releases/tag/v" + NEW})
                if p.startswith("/releases/expanded_assets/"):
                    html = "".join(
                        '<li><a href="/repo/releases/download/v%s/%s" rel="nofollow">x</a></li>' % (NEW, n)
                        for n in outer.files)
                    return self._send(200, html.encode(), "text/html; charset=utf-8")
                if p.startswith("/repo/releases/download/"):
                    name = p.rsplit("/", 1)[-1]
                    fp = outer.files.get(name)
                    if not fp or not pathlib.Path(fp).exists():
                        return self._send(404, b"no")
                    data = pathlib.Path(fp).read_bytes()
                    return self._send(200, data, "application/octet-stream")
                if p.startswith("/www/"):
                    fp = WWW / p[len("/www/"):]
                    if fp.is_file():
                        ctype = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                                 ".css": "text/css; charset=utf-8"}.get(fp.suffix, "application/octet-stream")
                        return self._send(200, fp.read_bytes(), ctype)
                return self._send(404, b"no")

            def log_message(self, *a):
                pass

        socketserver.TCPServer.allow_reuse_address = True
        self.httpd = socketserver.ThreadingTCPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.port

    def api_payload(self):
        base = "%s/repo/releases/download/v%s/" % (self.base, NEW)
        return {
            "tag_name": "v" + NEW, "name": "v%s — 점검" % NEW, "body": "새 판",
            "html_url": "%s/repo/releases/tag/v%s" % (self.base, NEW),
            "published_at": "2026-12-12T00:00:00Z",
            "assets": [
                {"name": n, "browser_download_url": base + n,
                 "size": pathlib.Path(fp).stat().st_size,
                 "digest": "sha256:" + updater.sha256_file(str(fp))}
                for n, fp in self.files.items()
            ],
        }

    def point_updater_at_me(self):
        """updater.py 의 주소 상수들을 이 가짜 서버로 바꾼다"""
        updater.SITE = self.base
        updater.DOWNLOAD_PREFIX = self.base + "/repo/releases/download/"
        updater.PAGE_LATEST = self.base + "/releases/latest"
        updater.PAGE_ASSETS = self.base + "/releases/expanded_assets/%s"
        updater.PAGE_TAG = self.base + "/repo/releases/tag/%s"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


# ============================================================ A. 페이지 대신 읽기
def test_page_fallback(c):
    print("\nA. API 가 막혔을 때 (403) — 릴리즈 웹 페이지에서 읽기")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="njsite-"))
    try:
        zip_path = make_release_zip(tmp / ("Nurungji-Diary-PC-v%s.zip" % NEW))
        site = Site(mode="blocked", files={zip_path.name: str(zip_path)})
        site.point_updater_at_me()
        try:
            os.environ["NURUNGJI_UPDATE_API"] = site.base + "/api/release"
            info = updater.fetch_latest(timeout=10)
            c.ok(info["version"] == NEW, "403 이어도 새 버전을 읽는다", str(info.get("version")))
            c.ok(info.get("source") == "page", "웹 페이지에서 읽었다고 표시한다", str(info.get("source")))
            asset = updater.pick_asset(info["assets"], installed=False)
            c.ok(asset is not None and asset["name"] == zip_path.name, "zip 자산을 고른다", str(asset))
            c.ok((asset or {}).get("size") == 0, "웹 페이지에는 정확한 크기가 없다 (0)", str((asset or {}).get("size")))
            updater.resolve_size(asset)
            c.ok((asset or {}).get("size") == zip_path.stat().st_size, "HEAD 로 정확한 크기를 채운다",
                 str((asset or {}).get("size")))
            c.ok(updater.url_allowed(asset["url"], "portable"), "이 저장소 주소는 허용")
            dest = tmp / "got.zip"
            updater.download(asset["url"], str(dest))
            ok, why = updater.verify_file(str(dest), asset["size"], "", "portable")
            c.ok(ok, "크기만으로도 확인해 설치한다 (SHA-256 없음)", why)

            # API 가 살아 있으면 예전처럼 API 를 먼저 쓴다
            site.mode = "api"
            info2 = updater.fetch_latest(timeout=10)
            c.ok(info2.get("source") == "api", "API 가 되면 API 를 쓴다", str(info2.get("source")))
            c.ok((updater.pick_asset(info2["assets"], False) or {}).get("sha256", "")[:6] != "", "digest → SHA-256")
        finally:
            os.environ.pop("NURUNGJI_UPDATE_API", None)
            site.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 압축이 깨진 파일은 설치하지 않는다
    tmp2 = pathlib.Path(tempfile.mkdtemp())
    try:
        bad = tmp2 / ("Nurungji-Diary-PC-v%s.zip" % NEW)
        bad.write_bytes(b"PK\x03\x04broken")
        ok, why = updater.verify_file(str(bad), bad.stat().st_size, "", "portable")
        c.ok(not ok and ("손상" in why or "압축" in why), "깨진 압축은 거절한다", why)
    finally:
        shutil.rmtree(tmp2, ignore_errors=True)


# ============================================================ B. 실제 흐름
def run_update(mode, blocked=False):
    """가짜 설치 폴더 + server.py 를 띄워 /api/update/apply 까지 실제로 돌린다"""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="njrun-"))
    base = tmp / "app"
    (base / "www").mkdir(parents=True)
    for f in ("server.py", "updater.py"):
        shutil.copy2(DESKTOP / f, base / f)
    for f in ("index.html", "app.js", "styles.css"):
        shutil.copy2(WWW / f, base / "www" / f)
    txt = (base / "server.py").read_text(encoding="utf-8")
    txt = re.sub(r'APP_VERSION = "[^"]*"', 'APP_VERSION = "%s"' % CUR, txt, count=1)
    (base / "server.py").write_text(txt, encoding="utf-8")
    port = free_port()
    (base / "config.json").write_text(json.dumps({"port": port, "clientSecret": "KEEP-ME"}), encoding="utf-8")
    (base / "데이터").mkdir()
    (base / "데이터" / "기록.txt").write_text("my-diary", encoding="utf-8")
    if mode == "installer":
        (base / "python").mkdir()
        fake = base / "python" / "pythonw.exe"
        # 리눅스 점검용 — 실제 윈도우에서는 pythonw.exe 가 이 일을 한다
        fake.write_text('#!/bin/sh\ncase "$1" in *server.py) exit 0 ;; esac\nexec %s "$@"\n' % sys.executable,
                        encoding="utf-8")
        fake.chmod(0o755)
        (base / "python" / "python.exe").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    zip_path = make_release_zip(tmp / ("Nurungji-Diary-PC-v%s.zip" % NEW))
    setup = tmp / ("Nurungji-Diary-PC-Setup-v%s.exe" % NEW)
    setup.write_bytes(b"MZ" + b"0" * 4096)          # 리눅스에서는 실행되지 않는다 (설치 실패 흐름 점검)
    files = {zip_path.name: str(zip_path)}
    if mode == "installer":
        files[setup.name] = str(setup)
    site = Site(mode="blocked" if blocked else "api", files=files)
    env = dict(os.environ, NURUNGJI_UPDATE_API=site.base + "/api/release",
               NURUNGJI_UPDATE_SITE=site.base)
    proc = subprocess.Popen([sys.executable, str(base / "server.py"), "--no-open"], cwd=str(base), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = {"check": None, "apply": None, "status": None, "log": "", "version": "", "data": "", "config": ""}
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/api/info" % port, timeout=1) as r:
                    if json.loads(r.read())["version"] == CUR:
                        break
            except Exception:
                time.sleep(0.2)
        with urllib.request.urlopen("http://127.0.0.1:%d/api/update/check" % port, timeout=30) as r:
            out["check"] = json.loads(r.read())
        asset = (out["check"] or {}).get("asset") or {}
        req = urllib.request.Request(
            "http://127.0.0.1:%d/api/update/apply" % port,
            data=json.dumps({"url": asset.get("url"), "size": asset.get("size"),
                             "sha256": asset.get("sha256")}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                out["apply"] = json.loads(r.read())
        except urllib.error.HTTPError as e:
            out["apply"] = {"ok": False, "error": "HTTP %d" % e.code}
        last = None
        for _ in range(600):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/api/update/status" % port, timeout=2) as r:
                    st = json.loads(r.read())
            except Exception:
                st = {"stage": "server-gone"}
            if st != last:
                out["status"] = st
                last = st
            if st.get("stage") in ("done", "error", "server-gone"):
                break
            time.sleep(0.5)
        log = base / "데이터" / "업데이트기록.txt"
        for _ in range(120):
            if log.exists() and "다이어리를 다시 켰습니다" in log.read_text(encoding="utf-8"):
                break
            time.sleep(0.5)
        out["log"] = log.read_text(encoding="utf-8") if log.exists() else ""
        out["version"] = re.search(r'APP_VERSION = "([^"]*)"', (base / "server.py").read_text(encoding="utf-8")).group(1)
        out["data"] = (base / "데이터" / "기록.txt").read_text(encoding="utf-8")
        out["config"] = (base / "config.json").read_text(encoding="utf-8")
        out["appjs"] = (base / "www" / "app.js").read_text(encoding="utf-8")
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        site.close()
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def test_real_flow(c):
    print("\nB. PC 업데이트 실제 흐름")
    r = run_update("portable", blocked=True)
    c.ok((r["check"] or {}).get("ok"), "check ok (API 403 → 웹 페이지)", str(r["check"])[:150])
    c.ok((r["check"] or {}).get("newer") is True, "새 버전이라고 알린다")
    c.ok((r["check"] or {}).get("source") == "page", "source=page", str((r["check"] or {}).get("source")))
    c.ok(((r["check"] or {}).get("asset") or {}).get("size", 0) > 0, "파일 크기를 채워 준다")
    c.ok((r["apply"] or {}).get("ok"), "apply 시작", str(r["apply"]))
    c.ok(r["version"] == NEW, "포터블 — 새 판으로 바뀌었다", r["version"])
    c.ok(r["data"] == "my-diary", "데이터 폴더는 그대로")
    c.ok("KEEP-ME" in r["config"], "config.json 보안 비밀은 그대로")
    c.ok("새 판 파일을 덮어썼습니다" in r["log"], "기록에 덮어쓴 사실이 남는다", r["log"][-160:])
    c.ok(out_has_new(r), "www/app.js 도 새 판")

    r2 = run_update("installer", blocked=False)
    c.ok((r2["check"] or {}).get("mode") == "installer", "설치형으로 인식한다", str((r2["check"] or {}).get("mode")))
    c.ok(r2["version"] == NEW, "설치 프로그램이 실패해도 압축으로 새 판이 된다", r2["version"])
    c.ok("설치 프로그램이 반영하지 못했습니다" in r2["log"], "설치 실패를 알아채고 압축으로 넘어갔다", r2["log"][-200:])
    c.ok(r2["data"] == "my-diary" and "KEEP-ME" in r2["config"], "설치형도 데이터·설정 유지")


def out_has_new(r):
    return r.get("appjs", "").strip().startswith("// new")


# ============================================================ C~E. 화면
SEED = r"""async () => {
  const days = [];
  const put = (offset, obj) => {
    const t = new Date();
    const d = new Date(t.getFullYear(), t.getMonth(), offset);
    if (d.getMonth() !== t.getMonth()) return;
    days.push(Object.assign({
      date: `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`,
      weather: null, temp: '', shift: null, mood: '', moods: [], memo: '', schedules: [], photos: [],
      meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
      meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
      shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
      evCharge: '', journal: [], updatedAt: Date.now()
    }, obj));
  };
  put(1, { shift: 'morning', weather: 'sunny', moods: ['good'],
    schedules: [{ id: 's1', time: '09:00', title: '주간 편성회의' }, { id: 's2', time: '14:30', title: '중계차 점검' }],
    journal: [{ id: 'j1', time: '18:10', title: '오전 뉴스 조정 완료', text: '' }] });
  put(3, { shift: 'afternoon', weather: 'rain', memo: '비 와서 퇴근길 막힘',
    schedules: [{ id: 's3', time: '10:00', title: '기자 회의' }], moods: ['tired'],
    photos: [{ id: 'p1', w: 4, h: 3, at: Date.now() }] });
  put(5, { shift: 'off', weather: 'cloud', memo: '김장 준비 — 배추 절이기',
    schedules: [{ id: 's4', time: '08:00', title: '김장김치' }],
    draw: { ar: 1.4, strokes: [{ m: 'pen', c: '#1f1b16', s: 1, p: [0.1, 0.1, 0.5, 0.4, 0.4, 0.5] }] } });
  put(8, { shift: 'morning', weather: 'snow', moods: ['calm', 'walk'],
    journal: [{ id: 'j2', time: '21:00', title: '정관 산책 30분', text: '' }] });
  await new Promise((res, rej) => {
    const rq = indexedDB.open('nurungji-diary', 3);
    rq.onsuccess = () => {
      const db = rq.result;
      const tx = db.transaction('days', 'readwrite');
      const st = tx.objectStore('days');
      for (const d of days) st.put(d);
      tx.oncomplete = () => { db.close(); res(days.length); };
      tx.onerror = () => rej(tx.error);
    };
    rq.onerror = () => rej(rq.error);
  });
  return days.length;
}"""

MEASURE = r"""() => {
  const out = [];
  document.querySelectorAll('.tab, .topbar-actions .chip, .mini-btn, .seg-btn, .memo-pill, .gc-btn, .btn').forEach(el => {
    if (!el.offsetParent || el.offsetHeight === 0) return;
    const cs = getComputedStyle(el);
    if (cs.overflow === 'auto' || cs.overflowX === 'auto') return;      // 밀어 보는 줄은 잘림이 아니다
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    if (el.closest('.wd-page') || el.closest('.year-print')) return;    // 종이(900px 배율)는 따로 잰다
    if (el.scrollWidth > el.clientWidth + 1) {
      out.push({ cls: String(el.className).slice(0, 40), t: (el.textContent || '').trim().slice(0, 16),
                 fs: parseFloat(cs.fontSize), sw: el.scrollWidth, cw: el.clientWidth });
    }
  });
  const de = document.documentElement;
  return { clipped: out, hscroll: de.scrollWidth > de.clientWidth + 1, vw: window.innerWidth };
}"""


def serve_www(port):
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    socketserver.TCPServer.allow_reuse_address = True
    h = functools.partial(Q, directory=str(WWW))
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", port), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


FAKE_INFO = {
    "ok": True, "current": CUR, "latest": NEW, "tag": "v" + NEW,
    "name": "v%s — 자동 업데이트 점검" % NEW, "notes": "새 버전 안내", "newer": True,
    "mode": "portable", "page": "https://github.com/ju78young/Diary/releases/tag/v" + NEW,
    "asset": {"name": "Nurungji-Diary-PC-v%s.zip" % NEW,
              "url": "https://github.com/ju78young/Diary/releases/download/v%s/Nurungji-Diary-PC-v%s.zip" % (NEW, NEW),
              "size": 644248, "sha256": "2" * 64},
}

FAKE_BRIDGE = """
window.__fakeUpdate = { checkCalls: 0, downloadCalls: 0, installCalls: 0, permission: true };
window.NurungjiBridge = {
  appVersion: () => '%s',
  platform: () => 'android',
  googleState: () => '{}',
  toast: () => {},
  updateCheck(id) {
    window.__fakeUpdate.checkCalls++;
    setTimeout(() => window.NurungjiUpdate.onCheck(id, JSON.stringify({
      ok: true, current: '%s', latest: '%s', tag: 'v%s',
      name: 'v%s — 안드로이드 점검', newer: true,
      asset: { name: 'Nurungji-Weekly-Diary-v%s-debug.apk',
               url: 'https://github.com/ju78young/Diary/releases/download/v%s/app.apk',
               size: 22464562, sha256: '3'.repeat(64) }
    })), 30);
  },
  updateDownload(id, url, name, size, sha) {
    window.__fakeUpdate.downloadCalls++;
    setTimeout(() => window.NurungjiUpdate.onProgress(id, 50, 100), 20);
    setTimeout(() => { window.NurungjiUpdate.onProgress(id, 100, 100);
                       window.NurungjiUpdate.onReady(id, true, '크기·SHA-256 확인');
                       if (window.__fakeUpdate.permission) window.NurungjiUpdate.onInstall(id, false, 'permission');
                       else window.NurungjiUpdate.onInstall(id, true, ''); }, 120);
  },
  updateInstall(id) { window.__fakeUpdate.installCalls++; window.NurungjiUpdate.onInstall(id, true, ''); }
};
"""


def test_ui(c):
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(parents=True, exist_ok=True)
    port = free_port()
    httpd = serve_www(port)
    base = "http://127.0.0.1:%d/" % port
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()

            # ---------- C. 월간 달력 (폰)
            print("\nC. 월간 달력")
            ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=3)
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(base + "index.html", wait_until="load")
            pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            pg.evaluate(SEED)
            pg.click('.tab[data-view="month"]')
            pg.wait_for_timeout(900)
            st = pg.evaluate("() => NurungjiTest.monthState()")
            c.ok(st["visible"], "월간 화면이 보인다")
            c.ok(35 <= st["cells"] <= 42, "한 달 칸(35~42개)이 그려진다", str(st["cells"]))
            c.ok(st["title"].endswith("월"), "상단 제목이 ‘○년 ○월’", st["title"])
            cell = pg.evaluate("() => NurungjiTest.monthCellText('%s')" % "2026-12-01")
            c.ok(True, "칸 글자(참고)", str(cell)[:60])
            pg.screenshot(path=str(SHOT / "p360_month.png"))
            # 근무현황·일정·사진·필기 유무가 칸에 보이는지 (넓은 화면에서)
            ctxw = b.new_context(viewport={"width": 1024, "height": 900}, device_scale_factor=2)
            pgw = ctxw.new_page()
            pgw.goto(base + "index.html", wait_until="load")
            pgw.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            pgw.evaluate(SEED)
            pgw.click('.tab[data-view="month"]')
            pgw.wait_for_timeout(900)
            wide = pgw.evaluate("() => NurungjiTest.monthCellText('%s')" % "2026-12-01")
            c.ok("오전" in (wide or ""), "넓은 화면 칸에 근무현황", str(wide)[:80])
            c.ok("09:00" in (wide or "") and "주간 편성회의" in (wide or ""), "칸에 일정(시간+이름)", str(wide)[:120])
            c.ok("📔" in (wide or "") or "오전 뉴스" in (wide or ""), "칸에 일지", str(wide)[:120])
            c3 = pgw.evaluate("() => NurungjiTest.monthCellText('%s')" % "2026-12-03")
            c.ok("📷" in (c3 or ""), "사진이 있으면 📷 표시", str(c3)[:100])
            c5 = pgw.evaluate("() => NurungjiTest.monthCellText('%s')" % "2026-12-05")
            c.ok("✍️" in (c5 or ""), "필기(손글씨)가 있으면 ✍️ 표시", str(c5)[:100])
            pgw.screenshot(path=str(SHOT / "pc1024_month.png"))

            # 달 넘기기 · 이번 달
            pgn = pgw.evaluate("() => NurungjiTest.monthStep(1)")
            pgw.wait_for_timeout(500)
            st2 = pgw.evaluate("() => NurungjiTest.monthState()")
            c.ok(st2["first"] != st["first"], "다음 달로 넘어간다", str(st2["first"]))
            pgw.click("#navPrev")
            pgw.wait_for_timeout(500)
            c.ok(pgw.evaluate("() => NurungjiTest.monthState()")["first"] == st["first"], "상단 ‹ 로 이전 달")

            # 항목 끄기 — 일정을 끄면 칸에서 사라진다
            pgw.evaluate("""() => { const s = JSON.parse(localStorage.getItem('nurungji.settings.v1') || '{}');
                s.dayFields = Object.assign({}, s.dayFields || {}, {schedule: false});
                s.dayFieldsAt = Date.now() + 1000;
                localStorage.setItem('nurungji.settings.v1', JSON.stringify(s)); }""")
            pgw.reload(wait_until="load")
            pgw.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            pgw.click('.tab[data-view="month"]')
            pgw.wait_for_timeout(800)
            off = pgw.evaluate("() => NurungjiTest.monthCellText('%s')" % "2026-12-01")
            c.ok("주간 편성회의" not in (off or ""), "일정 항목을 끄면 칸에서 빠진다", str(off)[:80])
            c.ok("오전" in (off or ""), "다른 항목은 그대로", str(off)[:80])
            ctxw.close()

            # 칸을 누르면 그날 일간으로
            pg.click('#monthView .mo-cell[data-date="%s"]' % "2026-12-01")
            pg.wait_for_timeout(700)
            dbg = pg.evaluate("() => NurungjiTest.debugState()")
            c.ok(dbg["view"] == "day" and dbg["day"] == "2026-12-01", "칸을 누르면 그날 일간으로", str(dbg))
            c.ok(not any("error" in e.lower() for e in errs), "화면 오류 없음", str(errs[:2]))
            ctx.close()

            # ---------- D. 글자 잘림
            print("\nD. 폰 360 · 아이패드 · PC — 버튼 글자")
            for label, w, h, sc in (("p360", 360, 780, 3), ("p430", 430, 900, 2),
                                    ("ipad", 834, 1112, 2), ("pc", 1280, 900, 1)):
                ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=sc)
                page = ctx.new_page()
                page.goto(base + "index.html", wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                page.evaluate(SEED)
                for view in ("day", "week", "month", "memo"):
                    page.click('.tab[data-view="%s"]' % view)
                    page.wait_for_timeout(700)
                    m = page.evaluate(MEASURE)
                    c.ok(not m["clipped"] and not m["hscroll"],
                         "%s / %s — 잘린 글자 없음" % (label, view),
                         json.dumps(m["clipped"][:4], ensure_ascii=False))
                page.click("#settingsBtn")
                page.wait_for_timeout(500)
                m = page.evaluate(MEASURE)
                c.ok(not m["clipped"], "%s / 설정 — 잘린 글자 없음" % label,
                     json.dumps(m["clipped"][:4], ensure_ascii=False))
                page.screenshot(path=str(SHOT / ("%s_settings.png" % label)))
                ctx.close()

            # ---------- E. 화면 속 업데이트
            print("\nE. 화면 속 업데이트")
            ctx = b.new_context(viewport={"width": 430, "height": 900}, device_scale_factor=2)
            page = ctx.new_page()
            applied = {"n": 0}
            ctx.route("**/api/update/check", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(FAKE_INFO)))
            ctx.route("**/api/update/apply", lambda route: (
                applied.__setitem__("n", applied["n"] + 1) or
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"ok": True, "started": True, "mode": "portable"}))))
            n = {"n": 0}

            def status_route(route):
                n["n"] += 1
                body = ({"stage": "download", "got": 322124, "total": 644248, "error": "", "done": False}
                        if n["n"] == 1 else
                        {"stage": "verify", "got": 644248, "total": 644248, "error": "", "done": False}
                        if n["n"] == 2 else
                        {"stage": "apply", "got": 644248, "total": 644248, "error": "", "done": False})
                route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
            ctx.route("**/api/update/status", status_route)
            page.goto(base + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.click("#settingsBtn")
            page.wait_for_timeout(300)
            page.click("#updateCheckBtn")
            page.wait_for_timeout(600)
            c.ok(NEW in page.locator("#updateState").inner_text(), "PC — 새 버전 안내")
            page.click(".app-update .au-btn")
            page.wait_for_timeout(500)
            c.ok(applied["n"] == 1, "PC — /api/update/apply 한 번", str(applied["n"]))
            c.ok("내려받는 중" in page.evaluate("() => NurungjiTest.updateBannerState().text"), "PC — 진행 안내")
            page.wait_for_timeout(1600)
            c.ok("바꾸는 중" in page.evaluate("() => NurungjiTest.updateBannerState().text"), "PC — 설치 준비 안내")
            page.screenshot(path=str(SHOT / "pc_update_progress.png"))
            ctx.close()

            # Android — 설치 권한을 허용하고 돌아오면 다시 내려받지 않고 설치 화면만 연다
            ctx = b.new_context(viewport={"width": 430, "height": 900}, device_scale_factor=2)
            page = ctx.new_page()
            page.add_init_script(FAKE_BRIDGE % (CUR, CUR, NEW, NEW, NEW, NEW, NEW))
            page.goto(base + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.click("#settingsBtn")
            page.wait_for_timeout(300)
            page.click("#updateCheckBtn")
            page.wait_for_timeout(600)
            page.evaluate("() => document.querySelector('.app-update .au-btn').click()")
            page.wait_for_timeout(900)
            st = page.evaluate("""() => { const b = document.querySelector('.app-update');
                if (!b) return { text: '', btn: '', btnHidden: true };
                const btn = b.querySelector('.au-btn');
                return { text: (b.querySelector('.au-text') || {}).textContent || '',
                         btn: (btn || {}).textContent || '', btnHidden: !!(btn || {}).hidden }; }""")
            c.ok("알 수 없는 앱 설치" in (st["text"] or ""), "권한이 없으면 그 안내로 바뀐다", str(st["text"]))
            c.ok(st["btn"] == "설치 화면 열기" and not st["btnHidden"], "권한 뒤 누를 단추가 있다", str(st["btn"]))
            page.screenshot(path=str(SHOT / "android_permission_retry.png"))
            page.evaluate("() => document.querySelector('.app-update .au-btn').click()")
            page.wait_for_timeout(500)
            c.ok(page.evaluate("() => window.__fakeUpdate.downloadCalls") == 1, "다시 내려받지 않는다",
                 str(page.evaluate("() => window.__fakeUpdate.downloadCalls")))
            c.ok(page.evaluate("() => window.__fakeUpdate.installCalls") == 1, "설치 화면을 다시 연다",
                 str(page.evaluate("() => window.__fakeUpdate.installCalls")))
            ctx.close()
            b.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def main():
    c = Checker()
    test_page_fallback(c)
    test_real_flow(c)
    test_ui(c)
    ok = c.summary()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
