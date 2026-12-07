#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""📓 v1.5.5 점검 — 인앱 자동 업데이트 (PC · Android · 웹)

    python3 tools/test_v155_update.py

확인하는 것
  A. PC 업데이트 모듈 (desktop/updater.py) — 순수 함수
     · 버전 비교(v1.5.10 > v1.5.9), 릴리즈 응답 정규화(digest → sha256), 실행 방식별 파일 고르기
     · 크기·SHA-256 확인, 저장소 밖 주소 거절, 압축 풀기 경로 탈출 방지
  B. PC 설치 도우미 — 다이어리가 끝난 뒤 파일을 바꾸고 다시 켜는지 (포터블 흐름)
     · 데이터·config.json 은 그대로, 나머지 파일은 새 판으로
  C. server.py /api/update/check — 가짜 GitHub 릴리즈로 실제 HTTP 응답 확인
  D. 화면 (Playwright)
     · 설정의 [업데이트 확인] · 새 버전 배너 · 닫기(다시 안 보기)
     · PC: 내려받기 진행률 → 확인 → 설치 준비 안내
     · Android: 진행률 → 설치 화면 안내, 구글 보안 비밀을 설정에 옮겨 두는지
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

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DESKTOP = ROOT / "desktop"
SHOT = ROOT / "preview_run" / "v155"
PORT = 8975
FAKE_GH = 8976


def _versions():
    """지금 빌드 버전(server.py)과 가짜 릴리즈 버전(한 단계 위) — 버전이 올라가도 점검이 그대로 맞는다."""
    src = (DESKTOP / "server.py").read_text(encoding="utf-8")
    v = re.search(r'APP_VERSION = "([^"]+)"', src).group(1)
    a, b, c = (int(x) for x in v.split("."))
    return v, "%d.%d.%d" % (a, b, c + 1)


CUR, NEW = _versions()

sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(DESKTOP))
import updater  # noqa: E402

def _fake_release(ver):
    base = "https://github.com/ju78young/Diary/releases/download/v%s/" % ver
    return {
        "tag_name": "v" + ver,
        "name": "v" + ver + " — 테스트 릴리즈",
        "body": "새 버전 안내\n둘째 줄",
        "html_url": "https://github.com/ju78young/Diary/releases/tag/v" + ver,
        "published_at": "2026-12-07T00:00:00Z",
        "assets": [
            {"name": "Nurungji-Diary-PC-Setup-v%s.exe" % ver,
             "browser_download_url": base + "Nurungji-Diary-PC-Setup-v%s.exe" % ver,
             "size": 9778677, "digest": "sha256:" + "1" * 64},
            {"name": "Nurungji-Diary-PC-v%s.zip" % ver,
             "browser_download_url": base + "Nurungji-Diary-PC-v%s.zip" % ver,
             "size": 644248, "digest": "sha256:" + "2" * 64},
            {"name": "Nurungji-Weekly-Diary-v%s-debug.apk" % ver,
             "browser_download_url": base + "Nurungji-Weekly-Diary-v%s-debug.apk" % ver,
             "size": 22464562, "digest": "sha256:" + "3" * 64},
        ],
    }


FAKE_RELEASE = _fake_release(NEW)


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


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ============================================================ A. updater
def test_updater(c):
    print("\nA. PC 업데이트 모듈")
    c.ok(updater.parse_version("v1.5.10") == (1, 5, 10), "버전 글자 → 숫자", str(updater.parse_version("v1.5.10")))
    c.ok(updater.is_newer("1.5.10", "1.5.9"), "v1.5.10 이 v1.5.9 보다 새 버전")
    c.ok(updater.is_newer("1.6", "1.5.99"), "v1.6 이 v1.5.99 보다 새 버전")
    c.ok(not updater.is_newer("1.5.05", "1.5.5"), "같은 버전(자리수 0)은 새 버전 아님")
    c.ok(not updater.is_newer("", "1.5.5"), "빈 버전은 새 버전 아님")

    info = updater.normalize(FAKE_RELEASE)
    c.ok(info["version"] == NEW and info["tag"] == "v" + NEW, "릴리즈 정규화 — 버전", info["version"])
    a = updater.pick_asset(info["assets"], installed=True)
    c.ok(a and a["name"].endswith("Setup-v%s.exe" % NEW), "설치형은 Setup.exe 를 고른다", (a or {}).get("name", "없음"))
    c.ok((a or {}).get("sha256") == "1" * 64, "digest → SHA-256", (a or {}).get("sha256", "")[:12])
    b = updater.pick_asset(info["assets"], installed=False)
    c.ok(b and b["name"] == "Nurungji-Diary-PC-v%s.zip" % NEW, "포터블은 zip 을 고른다", (b or {}).get("name", "없음"))
    c.ok(updater.pick_apk(info["assets"])["size"] == 22464562, "안드로이드는 APK 를 고른다")

    c.ok(updater.url_allowed("https://github.com/ju78young/Diary/releases/download/v%s/Nurungji-Diary-PC-Setup-v%s.exe" % (NEW, NEW), "installer"),
         "이 저장소 릴리즈 주소는 허용")
    c.ok(not updater.url_allowed("https://evil.example/x.exe", "installer"), "다른 주소는 거절")
    c.ok(not updater.url_allowed("https://github.com/ju78young/Diary/releases/download/v%s/other.exe" % NEW, "installer"),
         "이름이 맞지 않으면 거절")

    with tempfile.TemporaryDirectory() as d:
        exe = pathlib.Path(d) / ("Nurungji-Diary-PC-Setup-v%s.exe" % NEW)
        exe.write_bytes(b"MZ" + b"0" * 100)
        sha = updater.sha256_file(str(exe))
        c.ok(updater.verify_file(str(exe), 102, sha, "installer")[0], "크기·SHA-256 이 맞으면 통과")
        c.ok(not updater.verify_file(str(exe), 103, sha, "installer")[0], "크기가 다르면 거절")
        c.ok(not updater.verify_file(str(exe), 102, "0" * 64, "installer")[0], "SHA-256 이 다르면 거절")
        c.ok(not updater.verify_file(str(exe), 0, "", "installer")[0], "확인 기록이 없으면 거절")
        zipf = pathlib.Path(d) / ("Nurungji-Diary-PC-v%s.zip" % NEW)
        zipf.write_bytes(b"PK" + b"0" * 100)
        c.ok(not updater.verify_file(str(zipf), 102, updater.sha256_file(str(zipf)), "installer")[0],
             "설치형 자리에 zip 이 오면 거절")
        c.ok(not updater.verify_file(str(exe), 102, sha, "portable")[0], "포터블 자리에 exe 가 오면 거절")

        # 압축 풀기 — ../ 로 나가는 경로는 건너뛴다
        import zipfile
        evil = pathlib.Path(d) / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("ok.txt", "ok")
            z.writestr("../escape.txt", "no")
        out = pathlib.Path(d) / "out"
        updater.safe_extract(str(evil), str(out))
        c.ok((out / "ok.txt").exists(), "정상 파일은 풀린다")
        c.ok(not (pathlib.Path(d) / "escape.txt").exists(), "폴더 밖으로 나가는 경로는 건너뛴다")

    ps = updater.PS_APPLY_SCRIPT
    c.ok("ArgumentList '/S'" in ps, "윈도우 설치 도우미 — NSIS 조용한 설치(/S)")
    c.ok("/VERYSILENT" not in ps and "CLOSEAPPLICATIONS" not in ps,
         "Inno Setup 방식(/VERYSILENT·/CLOSEAPPLICATIONS)을 쓰지 않는다")
    c.ok("taskkill" not in ps.lower() and "Stop-Process" not in ps, "프로세스를 일괄 종료(taskkill/Stop-Process)하지 않는다")
    c.ok("Get-Process -Id $ProcessId" in ps, "오직 이 다이어리 PID 하나만 기다린다")
    c.ok("Remove-Item -LiteralPath $PSCommandPath" in ps, "도우미 스크립트가 끝나면 스스로 정리된다")
    c.ok("Remove-Item -LiteralPath $Target" in ps, "내려받은 설치 파일을 설치 뒤 정리한다")
    c.ok("tempfile.gettempdir" in (ROOT / "desktop" / "updater.py").read_text(encoding="utf-8"),
         "설치 파일은 설치 폴더 밖 시스템 임시 폴더에 받는다")
    outside = updater.update_dir()
    c.ok(not str(outside).startswith(str(ROOT)), "업데이트 폴더가 설치 폴더 밖이다", outside)
    c.ok("config.json" in ps and "되살렸" in ps, "설치 뒤 config.json(구글 보안 비밀)을 되살린다")
    c.ok("'데이터'" in ps and "-ne 'config.json'" in ps, "포터블 복사에서 데이터·config.json 은 건너뛴다")
    c.ok("다이어리를 다시 켰습니다" in ps, "설치 뒤 앱을 다시 켠다")
    c.ok("powershell.exe" in str(updater._prepare_ps.__code__.co_consts), "윈도우는 PowerShell 로 띄운다")


# ============================================================ B. 도우미
def test_apply_helper(c):
    print("\nB. PC 설치 도우미 (포터블 흐름)")
    base = pathlib.Path(tempfile.mkdtemp(prefix="nurungji-app-"))
    work = pathlib.Path(tempfile.mkdtemp(prefix="nurungji-upd-"))
    try:
        (base / "데이터").mkdir()
        (base / "데이터" / "기록.json").write_text("old-data", encoding="utf-8")
        (base / "config.json").write_text('{"clientSecret":"keep-me"}', encoding="utf-8")
        (base / "www").mkdir()
        (base / "www" / "app.js").write_text("old", encoding="utf-8")
        (base / "server.py").write_text(
            "import pathlib,time\npathlib.Path('데이터/다시켜짐.txt').write_text('yes',encoding='utf-8')\n",
            encoding="utf-8")

        extracted = work / "extracted" / "누룽지 다이어리 PC"
        (extracted / "www").mkdir(parents=True)
        (extracted / "www" / "app.js").write_text("new", encoding="utf-8")
        (extracted / "config.json").write_text('{"clientSecret":""}', encoding="utf-8")
        (extracted / "데이터").mkdir()
        (extracted / "데이터" / "빈.txt").write_text("new-data", encoding="utf-8")

        zipf = work / ("Nurungji-Diary-PC-v%s.zip" % NEW)
        zipf.write_bytes(b"PK")
        ok, why = updater.prepare_apply("portable", str(zipf), str(base), 999999, "")
        c.ok(ok, "설치 도우미를 띄운다", why)

        log = base / "데이터" / "업데이트기록.txt"
        for _ in range(80):
            if log.exists() and "다이어리를 다시 켰습니다" in log.read_text(encoding="utf-8"):
                break
            time.sleep(0.25)
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        c.ok("새 판 파일을 덮어썼습니다" in text, "새 판 파일을 덮어썼다", text[-200:])
        c.ok((base / "www" / "app.js").read_text(encoding="utf-8") == "new", "www 는 새 판으로 바뀌었다")
        c.ok((base / "데이터" / "기록.json").read_text(encoding="utf-8") == "old-data", "데이터 폴더는 그대로")
        c.ok((base / "config.json").read_text(encoding="utf-8") == '{"clientSecret":"keep-me"}',
             "config.json(구글 보안 비밀)은 그대로")
        for _ in range(40):
            if (base / "데이터" / "다시켜짐.txt").exists():
                break
            time.sleep(0.25)
        c.ok((base / "데이터" / "다시켜짐.txt").exists(), "업데이트 뒤 다이어리를 다시 켰다")
        for _ in range(40):
            if not (work / "apply_update.py").exists():
                break
            time.sleep(0.25)
        c.ok(not (work / "apply_update.py").exists(), "도우미 스크립트가 일을 마치고 스스로 정리된다")
    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


# ============================================================ C. 서버 엔드포인트
def test_server(c):
    print("\nC. server.py /api/update/check")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="nurungji-srv-"))
    gh = None
    srv = None
    try:
        (tmp / "www").mkdir()
        (tmp / "www" / "index.html").write_text("<html>ok</html>", encoding="utf-8")
        shutil.copy2(DESKTOP / "server.py", tmp / "server.py")
        shutil.copy2(DESKTOP / "updater.py", tmp / "updater.py")
        (tmp / "config.json").write_text(json.dumps({"port": free_port()}), encoding="utf-8")

        class GH(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(FAKE_RELEASE).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        socketserver.TCPServer.allow_reuse_address = True
        gh = socketserver.TCPServer(("127.0.0.1", FAKE_GH), GH)
        threading.Thread(target=gh.serve_forever, daemon=True).start()

        env = dict(os.environ, NURUNGJI_UPDATE_API="http://127.0.0.1:%d/release.json" % FAKE_GH)
        srv = subprocess.Popen([sys.executable, str(tmp / "server.py"), "--no-open"],
                               cwd=str(tmp), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        port = json.loads((tmp / "config.json").read_text(encoding="utf-8"))["port"]
        data = None
        for _ in range(60):
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/api/info" % port, timeout=1) as r:
                    json.loads(r.read().decode())
                with urllib.request.urlopen("http://127.0.0.1:%d/api/update/check" % port, timeout=5) as r:
                    data = json.loads(r.read().decode())
                break
            except Exception:
                time.sleep(0.2)
        c.ok(bool(data), "서버가 /api/update/check 에 답한다")
        if data:
            c.ok(data.get("ok"), "ok=true", json.dumps(data, ensure_ascii=False)[:160])
            c.ok(data.get("current") == CUR, "현재 버전 %s" % CUR, str(data.get("current")))
            c.ok(data.get("latest") == NEW and data.get("newer") is True, "새 버전 %s · newer=true" % NEW)
            c.ok(data.get("mode") == "portable", "파이썬 내장이 없으면 포터블로 본다", str(data.get("mode")))
            c.ok((data.get("asset") or {}).get("name") == "Nurungji-Diary-PC-v%s.zip" % NEW, "zip 자산을 준다")
        # 주소 검증 — 다른 곳의 exe 는 400
        req = urllib.request.Request("http://127.0.0.1:%d/api/update/apply" % port,
                                     data=json.dumps({"url": "https://evil.example/a.exe", "size": 1}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        code = 0
        try:
            urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as e:
            code = e.code
        c.ok(code == 400, "다른 주소로 설치는 400", str(code))
    finally:
        if srv:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except subprocess.TimeoutExpired:
                srv.kill()
        if gh:
            gh.shutdown()
            gh.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


# ============================================================ D. 화면
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve_www():
    handler = functools.partial(QuietHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


FAKE_INFO = {
    "ok": True, "current": CUR, "latest": NEW, "tag": "v" + NEW,
    "name": "v%s — 자동 업데이트 점검" % NEW, "notes": "새 버전 안내", "newer": True,
    "mode": "portable", "page": "https://github.com/ju78young/Diary/releases/tag/v" + NEW,
    "asset": {"name": "Nurungji-Diary-PC-v%s.zip" % NEW,
              "url": "https://github.com/ju78young/Diary/releases/download/v%s/Nurungji-Diary-PC-v%s.zip" % (NEW, NEW),
              "size": 644248, "sha256": "2" * 64},
}

FAKE_BRIDGE = """
window.__fakeUpdate = { checkCalls: 0, downloadCalls: 0, progress: 0 };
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
                       window.NurungjiUpdate.onInstall(id, true, ''); }, 120);
  },
  updateInstall() {}
};
""" % (CUR, CUR, NEW, NEW, NEW, NEW, NEW)


def test_ui(c):
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(parents=True, exist_ok=True)
    httpd = serve_www()
    applied = {"n": 0}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            base = "http://127.0.0.1:%d/" % PORT

            def new_page(android=False, fake_check=True):
                ctx = browser.new_context(viewport={"width": 430, "height": 900}, device_scale_factor=2)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                if android:
                    pg.add_init_script(FAKE_BRIDGE)
                if fake_check:
                    ctx.route("**/api/update/check", lambda route: route.fulfill(
                        status=200, content_type="application/json", body=json.dumps(FAKE_INFO)))
                ctx.route("**/api/update/apply", lambda route: (
                    applied.__setitem__("n", applied["n"] + 1) or
                    route.fulfill(status=200, content_type="application/json",
                                  body=json.dumps({"ok": True, "started": True, "mode": "portable"}))))
                status_n = {"n": 0}

                def status_route(route):
                    status_n["n"] += 1
                    if status_n["n"] == 1:
                        body = {"stage": "download", "got": 322124, "total": 644248, "error": "", "done": False}
                    elif status_n["n"] == 2:
                        body = {"stage": "verify", "got": 644248, "total": 644248, "error": "", "done": False}
                    else:
                        body = {"stage": "apply", "got": 644248, "total": 644248, "error": "", "done": False}
                    route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
                ctx.route("**/api/update/status", status_route)
                pg.goto(base + "index.html", wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                return ctx, pg, errs

            print("\nD. 화면 — PC 판")
            ctx, page, errs = new_page()
            c.ok(page.evaluate("() => NurungjiTest.platformKind()") == "pc", "PC 로 인식한다")
            page.click("#settingsBtn")
            page.wait_for_timeout(300)
            c.ok(page.locator("#updateCheckBtn").is_visible(), "설정에 [업데이트 확인] 단추가 있다")
            page.screenshot(path=str(SHOT / "settings_update.png"))
            page.click("#updateCheckBtn")
            page.wait_for_timeout(500)
            state = page.locator("#updateState").inner_text()
            c.ok(NEW in state, "직접 확인 — 새 버전 안내", state)
            btn = page.evaluate("() => NurungjiTest.updateBannerState()")
            c.ok(btn and btn["connected"], "새 버전이 있으면 배너가 뜬다")
            c.ok(btn and NEW in btn["text"], "배너에 새 버전이 보인다", str(btn and btn["text"]))
            c.ok(btn and btn["btn"] == "업데이트" and not btn["btnHidden"], "배너에 [업데이트] 단추")
            page.screenshot(path=str(SHOT / "banner_new_version.png"))

            page.click(".app-update .au-btn")
            page.wait_for_timeout(450)
            mid = page.evaluate("() => NurungjiTest.updateBannerState()")
            c.ok(applied["n"] == 1, "/api/update/apply 를 한 번 불렀다", str(applied["n"]))
            c.ok(mid and ("내려받는 중" in mid["text"] or "확인하는 중" in mid["text"]),
                 "내려받기 진행 안내", str(mid and mid["text"]))
            c.ok(mid and mid["progressHidden"] is False, "진행 막대(progress)가 보인다", str(mid and mid["progressHidden"]))
            page.screenshot(path=str(SHOT / "banner_progress.png"))
            page.wait_for_timeout(1800)
            done = page.evaluate("() => NurungjiTest.updateBannerState()")
            c.ok(done and "바꾸는 중" in done["text"], "설치 준비 안내로 바뀐다", str(done and done["text"]))
            c.ok(done and done["btnHidden"] is True, "그때는 누를 단추가 없다")
            c.ok(not any("error" in e.lower() for e in errs), "화면 오류 없음", str(errs[:2]))

            # 닫기 — 같은 버전은 다시 열어도 조용한 확인에서 안 뜬다
            page2 = ctx.new_page()
            page2.goto(base + "index.html", wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page2.wait_for_timeout(5000)
            c.ok(page2.evaluate("() => !!document.querySelector('.app-update')"),
                 "앱을 열면 조용한 확인으로 배너가 뜬다 (4.5초 뒤)")
            page2.click(".app-update .au-x")
            page2.wait_for_timeout(300)
            c.ok(page2.evaluate("() => !document.querySelector('.app-update')"), "닫으면 배너가 사라진다")
            page2.reload(wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page2.wait_for_timeout(5200)
            c.ok(page2.evaluate("() => !document.querySelector('.app-update')"),
                 "닫은 버전은 새로 열어도 다시 띄우지 않는다")
            ctx.close()

            print("\nE. 화면 — Android 앱(브리지 흉내)")
            ctx, page, errs = new_page(android=True)
            c.ok("Android 앱" in (page.locator("#appInfo").text_content() or ""), "Android 로 인식한다")
            page.evaluate("""() => { localStorage.setItem('nurungji.sync.v1',
                JSON.stringify({auto:true, deviceId:'dtest', clientSecret:'', clientId:''})); }""")
            page.wait_for_timeout(300)
            page.click("#settingsBtn")
            page.wait_for_timeout(250)
            page.click("#updateCheckBtn")
            page.wait_for_timeout(700)
            state = page.locator("#updateState").inner_text()
            c.ok(NEW in state, "Android — 새 버전 안내", state)
            c.ok(page.evaluate("() => window.__fakeUpdate.checkCalls") == 1, "네이티브 updateCheck 를 불렀다")
            page.evaluate("() => document.querySelector('.app-update .au-btn').click()")
            page.wait_for_timeout(900)
            btxt = page.evaluate("() => (document.querySelector('.app-update .au-text') || {}).textContent || ''")
            c.ok(page.evaluate("() => window.__fakeUpdate.downloadCalls") == 1, "네이티브 updateDownload 를 불렀다")
            c.ok("설치 화면" in btxt, "받은 뒤 설치 화면 안내", btxt)
            st = page.locator("#updateState").inner_text()
            c.ok("설치 화면" in st, "설정에도 설치 안내", st)
            page.screenshot(path=str(SHOT / "android_update_ready.png"))
            c.ok(not any("error" in e.lower() for e in errs), "화면 오류 없음", str(errs[:2]))
            ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def main():
    c = Checker()
    test_updater(c)
    test_apply_helper(c)
    test_server(c)
    test_ui(c)
    ok = c.summary()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
