#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🔄 v1.7.0 점검 — GitHub 비공개 저장소 동기화 · 구글 401/403 분리

    python3 tools/test_v170.py

확인하는 것
  A. 정적 — 버전(1.7.0 / versionCode 44 / sw 캐시) · docs 사본 일치 · 공개 파일에 토큰·보안 비밀 없음
  B. 구글 오류 분리 — 403(권한·한도)은 '연결 만료'가 아니고 토큰을 지우지 않는다 · 401 만 [다시 연결]
  C. GitHub 동기화 — 폰이 올리고 PC 가 받는다(사진 2MB 포함) · 한 파일만 · 커밋으로 쌓인다
  D. GitHub 이어쓰기 — PC 수정 → 폰이 check() 로 받는다 · 저장소에 기록이 중복되지 않는다
  E. GitHub 연결 — 저장소 자동 생성(비공개) · 공개 저장소 거부 · 토큰 거부(401) · 요청 한도(403)
  F. 화면 — 폰 360 · 아이패드 1024 · PC 1440 에서 동기화 카드가 잘리지 않는지 (스크린샷)
"""
import base64
import hashlib
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DESKTOP = ROOT / "desktop"
OUT = ROOT / "preview_run" / "v170"
PKG = OUT / "누룽지 다이어리 PC"
SHOT = ROOT / "preview_run" / "v170"
CID = "cid-test.apps.googleusercontent.com"
GH_SYNC = "nurungji_diary_sync.json"
GH_PHOTO = "photos/nurungji_photo_"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()
BASE = "http://127.0.0.1:%d/" % PORT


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
        return 1 if self.fail else 0


# ---------------------------------------------------------------- 가짜 GitHub
CORS = {
    "access-control-allow-origin": "*",
    "access-control-allow-headers": "Authorization, Content-Type, X-GitHub-Api-Version, Accept, Accept-Encoding",
    "access-control-allow-methods": "GET, POST, PATCH, PUT, DELETE, OPTIONS",
    "access-control-expose-headers": "ETag, Link",
}


class FakeGitHub:
    """api.github.com 을 흉내낸다 — 저장소·커밋·트리·블롭을 실제처럼 쌓는다."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.repos = {}
        self.tokens = {"ghp_goodtoken": "ju78young"}
        self.log = []
        self.limited = False
        self.fail_401 = False

    # --- 내부
    def sha(self, data):
        return hashlib.sha1(data).hexdigest()

    def new_repo(self, owner, name, private=True):
        repo = {"owner": owner, "name": name, "private": private,
                "default_branch": "main", "refs": {}, "commits": {}, "trees": {}, "blobs": {}}
        data = b"# Nurungji Diary Sync\n"
        b = self.sha(data)
        repo["blobs"][b] = data
        tree = [{"path": "README.md", "mode": "100644", "type": "blob", "sha": b, "size": len(data)}]
        t = self.sha(json.dumps(tree, sort_keys=True).encode())
        repo["trees"][t] = tree
        c = self.sha((t + "commit").encode())
        repo["commits"][c] = {"tree": t, "parents": []}
        repo["refs"]["main"] = c
        self.repos["%s/%s" % (owner, name)] = repo
        return repo

    def files(self, key, branch="main"):
        repo = self.repos[key]
        c = repo["refs"].get(branch)
        if not c:
            return {}
        tree = repo["trees"][repo["commits"][c]["tree"]]
        out = {}
        for e in tree:
            out[e["path"]] = repo["blobs"].get(e["sha"], b"")
        return out

    def commit_count(self, key):
        return len(self.repos[key]["commits"])

    def handle(self, method, path, query, body, headers):
        token = ""
        auth = headers.get("authorization") or headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        elif auth.lower().startswith("token "):
            token = auth[6:].strip()
        self.log.append((method, path))
        if self.limited:
            return 403, {"message": "API rate limit exceeded for user ID 1234."}
        if self.fail_401 or token not in self.tokens:
            return 401, {"message": "Bad credentials"}
        login = self.tokens[token]

        if path == "/user":
            return 200, {"login": login}
        if path == "/rate_limit":
            return 200, {"resources": {"core": {"limit": 5000, "remaining": 4999}}}

        m = re.match(r"^/repos/([^/]+)/([^/]+)(/.*)?$", path)
        if not m:
            return 404, {"message": "Not Found"}
        owner, name, rest = m.group(1), m.group(2), m.group(3) or ""
        key = "%s/%s" % (owner, name)

        if rest == "":
            if method == "GET":
                repo = self.repos.get(key)
                if not repo:
                    return 404, {"message": "Not Found"}
                return 200, {"full_name": key, "private": repo["private"],
                             "default_branch": repo["default_branch"]}
        if rest.startswith("/git/ref/heads/"):
            branch = urllib.parse.unquote(rest.rsplit("/", 1)[-1])
            repo = self.repos.get(key)
            if not repo or branch not in repo["refs"]:
                return 404, {"message": "Not Found"}
            if method == "GET":
                return 200, {"ref": "refs/heads/" + branch,
                             "object": {"sha": repo["refs"][branch], "type": "commit"}}
        if rest.startswith("/git/refs/heads/"):          # 갱신은 복수형 refs (PATCH)
            branch = urllib.parse.unquote(rest.rsplit("/", 1)[-1])
            repo = self.repos.get(key)
            if not repo or branch not in repo["refs"]:
                return 404, {"message": "Not Found"}
            if method == "PATCH":
                data = json.loads(body or "{}")
                repo["refs"][branch] = data.get("sha")
                return 200, {"ref": "refs/heads/" + branch, "object": {"sha": data.get("sha")}}
        if rest.startswith("/git/commits/"):
            sha = rest.split("/")[-1]
            repo = self.repos.get(key)
            if not repo or sha not in repo["commits"]:
                return 404, {"message": "Not Found"}
            if method == "GET":
                return 200, {"sha": sha, "tree": {"sha": repo["commits"][sha]["tree"]}}
            return 405, {"message": "Method Not Allowed"}
        if rest.startswith("/git/trees"):
            repo = self.repos.get(key)
            if method == "POST":
                data = json.loads(body or "{}")
                base = data.get("base_tree") or ""
                entries = list(repo["trees"].get(base, []))
                by_path = {e["path"]: e for e in entries}
                for e in data.get("tree") or []:
                    by_path[e["path"]] = {"path": e["path"], "mode": e.get("mode", "100644"),
                                          "type": "blob", "sha": e["sha"], "size": 0}
                entries = list(by_path.values())
                t = self.sha(json.dumps(entries, sort_keys=True).encode() + os.urandom(4))
                repo["trees"][t] = entries
                return 201, {"sha": t, "tree": entries}
            sha = rest.split("/")[-1]
            if sha not in repo["trees"]:
                return 404, {"message": "Not Found"}
            return 200, {"sha": sha, "tree": repo["trees"][sha], "truncated": False}
        if rest.startswith("/git/blobs/"):
            sha = rest.split("/")[-1]
            repo = self.repos.get(key)
            if not repo or sha not in repo["blobs"]:
                return 404, {"message": "Not Found"}
            data = repo["blobs"][sha]
            accept = (headers.get("accept") or headers.get("Accept") or "")
            if "raw" in accept:
                return 200, data                       # Accept: application/vnd.github.raw
            return 200, {"sha": sha, "size": len(data), "encoding": "base64",
                         "content": base64.b64encode(data).decode("ascii")}
        if rest == "/git/blobs" and method == "POST":
            repo = self.repos.get(key)
            data = json.loads(body or "{}")
            raw = base64.b64decode(data.get("content") or "")
            b = self.sha(raw + os.urandom(3).hex().encode())
            repo["blobs"][b] = raw
            return 201, {"sha": b}
        if rest == "/git/commits" and method == "POST":
            repo = self.repos.get(key)
            data = json.loads(body or "{}")
            c = self.sha((data.get("tree", "") + str(len(repo["commits"]))).encode() + os.urandom(3))
            repo["commits"][c] = {"tree": data.get("tree"), "parents": data.get("parents") or []}
            return 201, {"sha": c, "tree": {"sha": data.get("tree")}}
        return 404, {"message": "Not Found " + rest}

    def handle_user_repos(self, body):
        data = json.loads(body or "{}")
        name = data.get("name") or "repo"
        owner = "ju78young"
        self.new_repo(owner, name, private=bool(data.get("private", True)))
        return 201, {"full_name": "%s/%s" % (owner, name), "private": bool(data.get("private", True)),
                     "default_branch": "main"}


FAKE = FakeGitHub()


def route_handler(route, request):
    url = urllib.parse.urlparse(request.url)
    if request.method == "OPTIONS":
        return route.fulfill(status=204, headers=CORS, body=b"")
    body = request.post_data
    headers = dict(request.headers)
    if url.path == "/user/repos" and request.method == "POST":
        status, obj = FAKE.handle_user_repos(body)
    else:
        status, obj = FAKE.handle(request.method, url.path, url.query, body, headers)
    if isinstance(obj, bytes):
        return route.fulfill(status=status, headers=dict(CORS, **{"content-type": "application/octet-stream"}), body=obj)
    return route.fulfill(status=status, headers=dict(CORS, **{"content-type": "application/json"}),
                         body=json.dumps(obj).encode())


# ---------------------------------------------------------------- 페이지 도우미
SEED_DAY = """async ({ date, memo, photoSize }) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const day = {
    date, weather: 'sunny', temp: '12도', shift: 'morning', mood: 'good', memo,
    schedules: [{ id: 's1', time: '09:00', title: '아침 회의', done: false }],
    photos: [], meals: { breakfast: '', lunch: '김치찌개', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '12000', updatedAt: Date.now()
  };
  if (photoSize) {
    const c = document.createElement('canvas');
    c.width = photoSize.w; c.height = photoSize.h;
    const g = c.getContext('2d');
    const img = g.createImageData(c.width, c.height);
    for (let i = 0; i < img.data.length; i += 4) {
      img.data[i] = Math.random() * 255; img.data[i + 1] = Math.random() * 255;
      img.data[i + 2] = Math.random() * 255; img.data[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    const p = await new Promise(res => c.toBlob(res, 'image/jpeg', 0.92));
    const id = 'ptest' + Math.floor(Math.random() * 100000);
    await new Promise(res => {
      const t = db.transaction('photos', 'readwrite');
      t.objectStore('photos').put({ id, day: date, cat: 'day', blob: p, thumb: p, w: c.width, h: c.height, ts: Date.now() });
      t.oncomplete = res;
    });
    day.photos.push({ id, w: c.width, h: c.height, ts: Date.now() });
  }
  await new Promise(res => {
    const t = db.transaction('days', 'readwrite');
    t.objectStore('days').put(day); t.oncomplete = res;
  });
  db.close();
  return true;
}"""

READ_STATE = """async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const days = await new Promise(res => {
    const q = db.transaction('days').objectStore('days').getAll();
    q.onsuccess = () => res(q.result || []);
  });
  const photos = await new Promise(res => {
    const q = db.transaction('photos').objectStore('photos').getAll();
    q.onsuccess = () => res(q.result || []);
  });
  db.close();
  return {
    days: days.map(d => ({ date: d.date, memo: d.memo, photos: (d.photos || []).length })),
    photos: photos.map(p => ({ id: p.id, size: p.blob ? p.blob.size : 0 }))
  };
}"""

EDIT_DAY = """async ({ date, memo }) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const day = await new Promise(res => {
    const q = db.transaction('days').objectStore('days').get(date);
    q.onsuccess = () => res(q.result);
  });
  day.memo = memo; day.updatedAt = Date.now() + 5000;
  await new Promise(res => {
    const t = db.transaction('days', 'readwrite');
    t.objectStore('days').put(day); t.oncomplete = res;
  });
  db.close();
  return day.memo;
}"""


def build_package():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    subprocess.run([sys.executable, str(DESKTOP / "build_pc.py"), "--out", str(OUT)],
                   check=True, cwd=str(DESKTOP), stdout=subprocess.DEVNULL)


def start_server():
    proc = subprocess.Popen([sys.executable, "server.py", "--no-open", "--port", str(PORT), "--mock"],
                            cwd=str(PKG), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            with urllib.request.urlopen(BASE + "api/info", timeout=1) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.25)
    proc.terminate()
    raise SystemExit("서버가 뜨지 않았습니다")


def static_checks(c):
    print("· A. 정적")
    srv = (DESKTOP / "server.py").read_text(encoding="utf-8")
    sync = (WWW / "sync.js").read_text(encoding="utf-8")
    app = (WWW / "app.js").read_text(encoding="utf-8")
    idx = (WWW / "index.html").read_text(encoding="utf-8")
    sw = (WWW / "sw.js").read_text(encoding="utf-8")
    gradle = (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    bpc = (DESKTOP / "build_pc.py").read_text(encoding="utf-8")
    # 버전은 build_pc.py 한 곳에서 읽는다 (v1.7.1 이후 패치 번호가 올라가도 이 점검이 그대로 통과)
    mver = re.search(r'VERSION = "([\d.]+)"', bpc)
    ver = mver.group(1) if mver else ""
    c.ok(bool(ver) and ('APP_VERSION = "%s"' % ver) in srv, "server.py 버전 %s" % ver)
    c.ok("const VERSION = '%s';" % ver in sync, "sync.js 버전 %s" % ver)
    c.ok(bool(ver), "build_pc.py 버전 %s" % ver)
    mg = re.search(r'versionCode = (\d+)', gradle)
    c.ok(('versionName = "%s"' % ver) in gradle and mg is not None and int(mg.group(1)) >= 44,
         "앱 versionName %s · versionCode %s(>=44)" % (ver, mg.group(1) if mg else "?"))
    c.ok(("?v=%s" % ver) in idx, "index.html 자산 버전 %s" % ver)
    c.ok(("nurungji-diary-%s" % ver) in sw, "sw.js 캐시 %s" % ver)
    c.ok(("return v || '%s'" % ver) in app, "app.js 기본 버전 %s" % ver)
    for f in ("sync.js", "app.js", "index.html", "sw.js", "styles.css"):
        same = (ROOT / "docs" / f).read_text(encoding="utf-8") == (WWW / f).read_text(encoding="utf-8")
        c.ok(same, "docs/%s 가 앱 자산과 같다" % f)
    c.ok((DESKTOP / "sync.js").read_text(encoding="utf-8") == sync, "desktop/sync.js 가 앱 자산과 같다")

    # 공개 파일에 개인 정보·토큰이 없어야 한다
    bad = []
    for p in list(ROOT.glob("app/src/main/assets/www/*")) + list(ROOT.glob("docs/*")) + \
             [ROOT / "desktop" / "server.py", ROOT / "desktop" / "build_pc.py", ROOT / "README.md"]:
        if not p.is_file() or p.suffix.lower() not in (".js", ".html", ".py", ".md", ".json"):
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        if (re.search(r"GOCSPX-[A-Za-z0-9_-]{15,}", t) or re.search(r"ghp_[A-Za-z0-9]{25,}", t)
                or re.search(r"github_pat_[A-Za-z0-9_]{20,}", t)):
            bad.append(str(p.relative_to(ROOT)))
    c.ok(not bad, "공개 파일에 보안 비밀·토큰 없음", ",".join(bad))

    # 구조
    c.ok("GitHub 비공개 저장소" in sync and "구글 드라이브" in sync, "방식 고르기 문구 있음")
    c.ok("github.com/settings/tokens/new?scopes=repo" in sync, "토큰 발급 링크 있음")
    c.ok("function ghRequest" in sync and "function ghCreateCommit" in sync, "GitHub REST·Git Data 구현")
    c.ok("private: true, auto_init: true" in sync, "저장소 자동 생성은 비공개")
    c.ok("공개 저장소에는 기록을 올릴 수 없습니다" in sync, "공개 저장소 거부")


def main():
    c = Checker()
    static_checks(c)

    print("· 화면(UI)·동기화 점검")
    build_package()
    proc = start_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ================= B. 구글 401 / 403 분리 =================
            print("\n· B. 구글 오류 분리 (401 vs 403)")
            pc = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                     timezone_id="Asia/Seoul").new_page()
            pc_err = []
            pc.on("pageerror", lambda e: pc_err.append(str(e)))
            pc.set_default_timeout(90000)
            pc.goto(BASE, wait_until="networkidle")
            pc.wait_for_timeout(1200)
            pc.evaluate("() => window.NurungjiSync.setProvider('drive')")
            pc.evaluate("() => window.NurungjiSync.setClient(%s, '')" % json.dumps(CID))
            pc.evaluate("() => window.NurungjiSync.connect()")
            pc.wait_for_timeout(1500)
            c.ok(pc.evaluate("() => window.NurungjiSync.isConnected()"), "가짜 드라이브 연결됨")

            quota_body = json.dumps({"error": {"code": 403, "message": "The user has exceeded their Drive storage quota",
                                               "errors": [{"domain": "usageLimits", "reason": "storageQuotaExceeded"}]}})
            pc.route("**/api/google", lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"status": 403, "body": quota_body})))
            r403 = pc.evaluate("() => window.NurungjiSync.sync({silent:true})")
            st = pc.evaluate("() => window.NurungjiSync.settings()")
            c.ok(bool(r403 and not r403.get("ok")), "403 동기화는 실패로 끝난다")
            c.ok("저장공간" in (r403 or {}).get("error", ""), "403 이유를 숨기지 않고 보여 준다", (r403 or {}).get("error", "")[:80])
            c.ok("HTTP 403" in (r403 or {}).get("error", ""), "403 에 구글 HTTP 코드가 함께 보인다")
            c.ok(not st.get("needsReconnect"), "403 은 '연결 만료'로 만들지 않는다")
            c.ok(pc.evaluate("() => window.NurungjiSync.isConnected()"), "403 뒤에도 연결 상태 유지(토큰 유지)")
            c.ok(float(st.get("blockedUntil") or 0) > time.time() * 1000 - 1000, "403 뒤 잠시 자동 동기화를 멈춘다")

            # 401 — 진짜 만료
            pc.evaluate("() => { const s = window.NurungjiSync.settings(); s.blockedUntil = 0; localStorage.setItem('nurungji.sync.v1', JSON.stringify(s)); }")
            pc.unroute("**/api/google")
            unauth = json.dumps({"error": {"code": 401, "message": "Invalid Credentials", "status": "UNAUTHENTICATED"}})
            pc.route("**/api/google", lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"status": 401, "body": unauth})))
            r401 = pc.evaluate("() => window.NurungjiSync.sync({silent:true})")
            st2 = pc.evaluate("() => window.NurungjiSync.settings()")
            c.ok(bool(st2.get("needsReconnect")), "401 은 [다시 연결] 상태로 만든다")
            c.ok("만료" in (r401 or {}).get("error", ""), "401 안내에 '만료'가 들어간다", (r401 or {}).get("error", "")[:80])
            c.ok(not pc.evaluate("() => window.NurungjiSync.isConnected()"), "401 뒤에는 연결됨으로 보지 않는다")
            pc.unroute("**/api/google")

            # 서버가 403 을 '연결 만료'로 뭉뚱그리지 않는지 (파이썬 함수 직접)
            sys.path.insert(0, str(DESKTOP))
            import server as srvmod  # noqa: E402
            srvmod.STATE["client_id"] = CID
            srvmod.STATE["client_secret"] = ""
            f = srvmod._token_error(401, json.dumps({"error": "invalid_client", "error_description": "Unauthorized"}))
            c.ok(f.kind == "client" and "invalid_client" in str(f), "서버: 401 invalid_client → 설정 문제로 분류")
            f2 = srvmod._token_error(400, json.dumps({"error": "invalid_grant", "error_description": "Token has been expired"}))
            c.ok(f2.kind == "expired", "서버: invalid_grant → 다시 연결")
            f3 = srvmod._token_error(503, "{}")
            c.ok(f3.kind == "transient", "서버: 503 → 잠시 막힘(토큰 유지)")

            # ================= C. GitHub 왕복 =================
            print("\n· C. GitHub 비공개 저장소 왕복")
            FAKE.reset()
            phone = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                        timezone_id="Asia/Seoul").new_page()
            phone_err = []
            phone.on("pageerror", lambda e: phone_err.append(str(e)))
            phone.set_default_timeout(120000)
            phone.route("https://api.github.com/**", route_handler)
            phone.goto(BASE, wait_until="networkidle")
            phone.wait_for_timeout(1200)
            phone.evaluate(SEED_DAY, {"date": "2026-12-15", "memo": "폰에서 쓴 일기",
                                      "photoSize": {"w": 2200, "h": 1600}})
            phone.evaluate("() => { const s = window.NurungjiSync.settings(); s.ghToken = 'ghp_goodtoken'; s.ghRepo = ''; s.provider = 'github'; localStorage.setItem('nurungji.sync.v1', JSON.stringify(s)); }")
            phone.reload(wait_until="networkidle")
            phone.wait_for_timeout(1500)
            ok_conn = phone.evaluate("() => window.NurungjiSync.gh.connect()")
            phone.wait_for_timeout(500)
            stc = phone.evaluate("() => window.NurungjiSync.settings()")
            c.ok(bool(ok_conn) and stc.get("ghRepo") == "ju78young/Nurungji-Diary-Sync",
                  "저장소를 자동으로 만든다 (%s)" % stc.get("ghRepo"))
            c.ok(FAKE.repos.get("ju78young/Nurungji-Diary-Sync", {}).get("private") is True, "만든 저장소는 비공개")
            r1 = phone.evaluate("() => window.NurungjiSync.sync({silent:true})")
            c.ok(bool(r1 and r1.get("ok")), "폰 첫 GitHub 동기화 %s" % (r1,))
            key = "ju78young/Nurungji-Diary-Sync"
            files = FAKE.files(key)
            c.ok(GH_SYNC in files, "저장소에 동기화 파일이 생겼다")
            photos = [k for k in files if k.startswith(GH_PHOTO)]
            c.ok(len(photos) == 1, "사진 1장이 저장소에 올라갔다 (%d)" % len(photos))
            c.ok(len(files[photos[0]]) > 1024 * 1024 if photos else False,
                  "1MB 넘는 사진도 Git Data 로 그대로 올라간다 (%d B)" % (len(files[photos[0]]) if photos else 0))
            body = json.loads(files[GH_SYNC].decode("utf-8"))
            c.ok([d.get("memo") for d in body.get("days", [])] == ["폰에서 쓴 일기"], "동기화 파일에 폰 기록이 들어 있다")
            c.ok(body.get("provider") == "github", "동기화 파일에 방식 표시")
            first_commits = FAKE.commit_count(key)
            c.ok(first_commits >= 2, "GitHub 커밋으로 쌓인다 (%d개)" % first_commits)

            # PC 가 받는다 — 같은 저장소, 다른 기기
            pc2 = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                      timezone_id="Asia/Seoul").new_page()
            pc2_err = []
            pc2.on("pageerror", lambda e: pc2_err.append(str(e)))
            pc2.set_default_timeout(120000)
            pc2.route("https://api.github.com/**", route_handler)
            pc2.goto(BASE, wait_until="networkidle")
            pc2.wait_for_timeout(1200)
            pc2.evaluate("() => { const s = window.NurungjiSync.settings(); s.ghToken = 'ghp_goodtoken'; s.ghRepo = 'ju78young/Nurungji-Diary-Sync'; s.provider = 'github'; localStorage.setItem('nurungji.sync.v1', JSON.stringify(s)); }")
            pc2.reload(wait_until="networkidle")
            pc2.wait_for_timeout(1500)
            ok2 = pc2.evaluate("() => window.NurungjiSync.gh.connect()")
            r2 = pc2.evaluate("() => window.NurungjiSync.sync({silent:true})")
            c.ok(bool(ok2), "PC 가 같은 저장소에 연결")
            c.ok(bool(r2 and r2.get("ok")), "PC 동기화 %s" % (r2,))
            got = pc2.evaluate(READ_STATE)
            c.ok([d["memo"] for d in got["days"]] == ["폰에서 쓴 일기"], "PC 가 폰 기록을 받았다 %s" % (got["days"],))
            c.ok(len(got["photos"]) == 1 and got["photos"][0]["size"] > 1024 * 1024,
                  "PC 가 사진도 받았다 %s" % (got["photos"],))
            files2 = FAKE.files(key)
            c.ok(len([k for k in files2 if k.startswith(GH_PHOTO)]) == 1, "사진이 중복으로 늘지 않는다")
            body2 = json.loads(files2[GH_SYNC].decode("utf-8"))
            c.ok(len(body2.get("days", [])) == 1, "저장소 기록이 중복되지 않는다 (%d일)" % len(body2.get("days", [])))

            # ================= D. 이어쓰기 =================
            print("\n· D. PC 수정 → 폰이 받기")
            pc2.evaluate(EDIT_DAY, {"date": "2026-12-15", "memo": "PC 에서 고침"})
            r3 = pc2.evaluate("() => window.NurungjiSync.sync({silent:true})")
            c.ok(bool(r3 and r3.get("ok")), "PC 수정 동기화 %s" % (r3,))
            body3 = json.loads(FAKE.files(key)[GH_SYNC].decode("utf-8"))
            c.ok([d.get("memo") for d in body3.get("days", [])] == ["PC 에서 고침"], "저장소에 PC 수정 반영")
            phone.evaluate("() => window.NurungjiSync.check()")
            phone.wait_for_timeout(2500)
            got3 = phone.evaluate(READ_STATE)
            c.ok([d["memo"] for d in got3["days"]] == ["PC 에서 고침"], "폰이 check() 로 PC 수정을 받았다 %s" % (got3["days"],))
            c.ok(not phone_err and not pc2_err and not pc_err, "화면 JS 오류 없음 %s" % ((phone_err + pc2_err + pc_err)[:3],))

            # ================= E. 연결 예외 =================
            print("\n· E. 연결 예외")
            # 공개 저장소 거부
            FAKE.new_repo("ju78young", "public-diary", private=False)
            before = FAKE.commit_count("ju78young/public-diary")
            pub = phone.evaluate("() => { const s = window.NurungjiSync.settings(); s.ghRepo = 'ju78young/public-diary'; s.ghToken = 'ghp_goodtoken'; s.ghNeedsConnect = false; s.lastError = ''; const el = document.querySelector('#ghRepo'); if (el) el.value = 'ju78young/public-diary'; const tk = document.querySelector('#ghToken'); if (tk) tk.value = 'ghp_goodtoken'; return window.NurungjiSync.gh.connect(); }")
            phone.wait_for_timeout(400)
            stpub = phone.evaluate("() => window.NurungjiSync.settings()")
            c.ok("공개 저장소" in (stpub.get("lastError") or ""), "공개 저장소에는 올리지 않는다", (stpub.get("lastError") or "")[:70])
            c.ok(FAKE.commit_count("ju78young/public-diary") == before, "공개 저장소에 커밋을 만들지 않았다")

            # 토큰 거부
            phone.evaluate("() => { const s = window.NurungjiSync.settings(); s.ghToken = 'ghp_badtoken'; s.ghRepo = 'ju78young/Nurungji-Diary-Sync'; s.ghLogin=''; localStorage.setItem('nurungji.sync.v1', JSON.stringify(s)); }")
            phone.reload(wait_until="networkidle")
            phone.wait_for_timeout(1200)
            bad = phone.evaluate("() => window.NurungjiSync.sync({silent:true})")
            stbad = phone.evaluate("() => window.NurungjiSync.settings()")
            c.ok(bool(stbad.get("ghNeedsConnect")), "잘못된 토큰은 [다시 연결] 상태")
            c.ok("401" in (stbad.get("lastError") or ""), "토큰 거부 이유(HTTP 401)를 보여 준다", (stbad.get("lastError") or "")[:70])

            # 요청 한도
            phone.evaluate("() => { const s = window.NurungjiSync.settings(); s.ghToken = 'ghp_goodtoken'; s.ghLogin = 'ju78young'; s.ghNeedsConnect = false; s.blockedUntil = 0; localStorage.setItem('nurungji.sync.v1', JSON.stringify(s)); }")
            phone.reload(wait_until="networkidle")
            phone.wait_for_timeout(1200)
            FAKE.limited = True
            lim = phone.evaluate("() => window.NurungjiSync.sync({silent:true})")
            stlim = phone.evaluate("() => window.NurungjiSync.settings()")
            c.ok("한도" in (lim or {}).get("error", "") or "한도" in (stlim.get("lastError") or ""),
                  "요청 한도(403)를 '한도'로 알린다", (lim or {}).get("error", "")[:70])
            c.ok(float(stlim.get("blockedUntil") or 0) > 0, "한도에 걸리면 잠시 쉰다")
            FAKE.limited = False

            # ================= F. 화면 =================
            print("\n· F. 화면(스크린샷)")

            def open_sync(page, vp):
                page.set_viewport_size(vp)
                page.evaluate("() => { const s = window.NurungjiSync.settings(); s.blockedUntil = 0; s.ghNeedsConnect = false; s.ghToken='ghp_goodtoken'; s.ghRepo='ju78young/Nurungji-Diary-Sync'; s.ghLogin='ju78young'; s.provider='github'; localStorage.setItem('nurungji.sync.v1', JSON.stringify(s)); }")
                page.reload(wait_until="networkidle")
                page.wait_for_timeout(1500)
                page.click("#settingsBtn")
                page.wait_for_timeout(700)

            def shoot(page, path, extra=0):
                """동기화 카드가 화면 위쪽에 오도록 설정 창을 스크롤한 뒤 그대로 찍는다."""
                page.evaluate("""(extra) => {
                  window.scrollTo(0, 0);
                  const body = document.querySelector('#settingsModal .sheet-body');
                  const s = document.querySelector('#sectSync');
                  if (body && s) body.scrollTop = body.scrollTop + (s.getBoundingClientRect().top - body.getBoundingClientRect().top) - 8 + extra;
                }""", extra)
                page.wait_for_timeout(320)
                page.screenshot(path=str(path))

            # 폭이 좁은 360 에서 먼저 가로 넘침이 없는지 (레이아웃 점검)
            open_sync(phone, {"width": 360, "height": 800})
            over360 = phone.evaluate("""() => {
              const el = document.querySelector('#sectSync');
              const box = el.getBoundingClientRect();
              const wide = [...el.querySelectorAll('*')].filter(n => {
                const r = n.getBoundingClientRect();
                return r.width > 0 && (r.right > box.right + 1.5 || r.left < box.left - 1.5);
              });
              return { w: Math.round(box.width), over: wide.slice(0, 3).map(n => n.id || n.className || n.tagName) };
            }""")
            c.ok(not over360["over"], "360px 에서 카드가 가로로 넘치지 않는다", str(over360))

            for name, vp, page in (("phone", {"width": 390, "height": 844}, phone),
                                   ("ipad", {"width": 1024, "height": 1366}, pc2),
                                   ("pc", {"width": 1440, "height": 900}, pc2)):
                open_sync(page, vp)
                over = page.evaluate("""() => {
                  const el = document.querySelector('#sectSync');
                  const box = el.getBoundingClientRect();
                  const wide = [...el.querySelectorAll('*')].filter(n => {
                    const r = n.getBoundingClientRect();
                    return r.width > 0 && (r.right > box.right + 1.5 || r.left < box.left - 1.5);
                  });
                  return { w: Math.round(box.width), over: wide.slice(0, 3).map(n => n.id || n.className || n.tagName) };
                }""")
                c.ok(not over["over"], "%s(%dpx) 카드가 가로로 넘치지 않는다" % (name, vp["width"]), str(over))
                path = SHOT / ("v170_%s_github.png" % name)
                shoot(page, path, 0)
                c.ok(path.exists(), "스크린샷 %s" % path.name)
                p2b = SHOT / ("v170_%s_github_b.png" % name)
                shoot(page, p2b, 380)
                c.ok(p2b.exists(), "스크린샷 %s" % p2b.name)
                if name == "phone":
                    shoot(page, SHOT / "v170_phone_drive_top.png", 0)
                    page.click("#syncProviderSeg .seg-btn[data-prov='drive']")
                    page.wait_for_timeout(500)
                    p3 = SHOT / "v170_phone_drive.png"
                    page.screenshot(path=str(p3))
                    c.ok(p3.exists(), "스크린샷 %s" % p3.name)

            browser.close()
    finally:
        proc.terminate()

    return c.summary()


if __name__ == "__main__":
    sys.exit(main())
