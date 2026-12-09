#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""📓 v1.5.6 점검 — Windows PC 설치형 '아무 반응 없이 종료' 수정

    python3 tools/test_v156_embed_path.py

왜 났던 문제인가 (v1.5.5)
  · 설치본은 `$INSTDIR\\python\\pythonw.exe "$INSTDIR\\server.py"` 로 뜬다.
  · 내장 파이썬(python-embed)의 `python312._pth` 에는 `python312.zip` 과 `.` 만 있고 `..` 가 없다.
  · `._pth` 가 있으면 스크립트가 있는 폴더($INSTDIR)는 sys.path 에 자동으로 들어가지 않는다.
  · v1.5.5 에서 server.py 위쪽에 `import updater` 가 생겼는데, 그 import 가 stdout/stderr
    로그 리다이렉트보다 먼저라 pythonw.exe 에서는 ModuleNotFoundError 로 조용히 죽었다.

확인하는 것
  A. desktop/server.py 의 순서 (정적)
     · HERE(스크립트 폴더)를 sys.path 에 넣는 코드가 `import updater` 보다 위에 있다
     · stdout/stderr → 데이터/실행로그.txt 리다이렉트도 `import updater` 보다 위에 있다
     · APP_VERSION 이 1.5.6
  B. 격리 모드(python -I) — Windows 내장 파이썬 `._pth` 와 같은 조건
     · `updater` 가 정상으로 임포트된다 (예전 판에서는 ModuleNotFoundError)
     · `server.py --no-open` 이 실제로 서버를 열고 HTTP 로 답한다 (Server: NurungjiDiary/1.5.6)
     · /api/update/status 가 JSON 으로 답한다 (업데이트 모듈이 붙어 있다는 증거)
  C. pythonw.exe 흉내 (stdout/stderr = None)
     · updater.py 가 없어도 server.py 가 죽지 않고, 실패 내용이 데이터/실행로그.txt 에 남는다
  D. 설치본 payload (build_setup.prepare_payload)
     · payload/python/python312._pth 에 `..` 가 들어간다 (이중 안전장치)
     · 이미 `..` 가 있는 파일은 건드리지 않는다
"""
import json
import os
import re
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
APPVER = re.search(r'APP_VERSION = "([\d.]+)"',
                    (ROOT / "desktop" / "server.py").read_text(encoding="utf-8")).group(1)
DESKTOP = ROOT / "desktop"
sys.path.insert(0, str(DESKTOP))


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


def http_get(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "nurungji-test"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, dict(r.headers), r.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- A. 정적
def check_server_order(c):
    src = (DESKTOP / "server.py").read_text(encoding="utf-8")
    # 주석이 아니라 실제 import 줄 (줄 맨 앞이 import updater) 을 찾는다
    m = re.search(r"(?m)^[ \t]*import updater\b", src)
    i_updater = m.start() if m else -1
    i_here = src.find("if HERE not in sys.path:")
    i_insert = src.find("sys.path.insert(0, HERE)")
    i_log = src.find("sys.stdout = _log")
    i_logcond = src.find("if sys.stdout is None or sys.stderr is None:")

    c.ok(i_updater > 0, "server.py 가 updater 를 임포트한다 (실제 import 줄)")
    c.ok(src.count("import updater") >= 1, "server.py 안에 import updater 가 있다")
    c.ok(0 < i_here < i_updater, "sys.path 확인이 import updater 보다는 위에 있다",
         "HERE=%d updater=%d" % (i_here, i_updater))
    c.ok(0 < i_insert < i_updater, "스크립트 폴더를 sys.path 맨 앞에 넣는다",
         "insert=%d updater=%d" % (i_insert, i_updater))
    c.ok(0 < i_logcond < i_updater and 0 < i_log < i_updater,
         "stdout/stderr 로그 리다이렉트가 import updater 보다 위에 있다",
         "log=%d updater=%d" % (i_log, i_updater))
    c.ok("실행로그.txt" in src[i_logcond:i_updater or len(src)][:800],
         "리다이렉트가 '데이터/실행로그.txt' 로 간다")
    c.ok(APPVER in src, "server.py APP_VERSION " + APPVER)

    # HERE 정의가 import updater 보다 앞이고, 뒤에서 다시 덮어쓰지 않는다
    c.ok(src.count("HERE = os.path.dirname(os.path.abspath(__file__))") == 1,
         "HERE 정의는 한 번만 (뒤에서 다시 계산하지 않는다)")

    # 업데이트 모듈이 없어도 화면이 막히지 않는다
    c.ok("if updater is None:" in src, "updater 가 없을 때를 대비한 분기가 있다")


# ---------------------------------------------------------------- B. 격리 모드
def check_isolated_import(c):
    code = (
        "import runpy, sys\n"
        "print('PATHS:' + '|'.join(sys.path))\n"
        "runpy.run_path(%r, run_name='probe')\n"
        "print('IMPORT-OK')\n"
    ) % str(DESKTOP / "server.py")
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    out = (p.stdout or "") + (p.stderr or "")
    c.ok("IMPORT-OK" in out, "python -I (격리 모드)에서 server.py 가 updater 를 임포트한다",
         out.strip().splitlines()[-1] if out.strip() else "출력 없음")
    c.ok("ModuleNotFoundError" not in out, "ModuleNotFoundError 가 없다",
         out.strip()[-300:])
    # 격리 모드에서는 스크립트 폴더가 sys.path 에 없어야 한다 (= 예전엔 여기서 죽었다)
    paths = next((ln[6:] for ln in out.splitlines() if ln.startswith("PATHS:")), "")
    c.ok(str(DESKTOP) not in paths.split("|"),
         "python -I 는 스크립트 폴더를 sys.path 에 넣지 않는다 (Windows ._pth 와 같은 조건)",
         paths[:200])


def check_isolated_server(c):
    port = free_port()
    env = dict(os.environ)
    p = subprocess.Popen([sys.executable, "-I", str(DESKTOP / "server.py"), "--no-open",
                          "--port", str(port)],
                         cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, env=env)
    line = {"v": ""}

    def reader():
        for ln in p.stdout:
            line["v"] += ln

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    status = None
    headers = {}
    body = ""
    try:
        end = time.time() + 25
        while time.time() < end:
            try:
                status, headers, body = http_get("http://127.0.0.1:%d/api/update/status" % port)
                break
            except Exception:
                time.sleep(0.3)
        c.ok(status == 200, "격리 모드에서 server.py 가 실제로 떠서 HTTP 로 답한다",
             "status=%s log=%s" % (status, line["v"][-300:]))
        c.ok(("NurungjiDiary/" + APPVER) in (headers.get("Server") or ""),
             "서버 헤더가 NurungjiDiary/" + APPVER, str(headers.get("Server")))
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        c.ok(isinstance(data, dict) and bool(data),
             "/api/update/status 가 JSON 으로 답한다 (업데이트 모듈 연결됨)", body[:200])
        c.ok(p.poll() is None, "서버가 스스로 죽지 않고 살아 있다",
             "returncode=%s" % p.poll())
    finally:
        try:
            http_get("http://127.0.0.1:%d/api/quit" % port, timeout=3)
        except Exception:
            pass
        time.sleep(0.8)
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()


# ---------------------------------------------------------------- C. pythonw 흉내
def check_pythonw_without_updater(c):
    """stdout/stderr 가 없는(pythonw.exe) 조건에서 updater 가 없어도 죽지 않고 로그를 남기는가.

    desktop 폴더를 임시로 복사하면서 updater.py 는 일부러 빼 둔다 → 예전 판이면 그 자리에서 죽는다.
    """
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="diary156-")) / "install"
    tmp.mkdir(parents=True)
    try:
        shutil.copy2(DESKTOP / "server.py", tmp / "server.py")
        www = tmp / "www"
        www.mkdir()
        (www / "index.html").write_text("<!doctype html><title>t</title>책", encoding="utf-8")
        code = (
            "import sys, runpy\n"
            "sys.stdout = None\n"
            "sys.stderr = None\n"
            "runpy.run_path(%r, run_name='probe')\n"
            "import builtins\n"
            "open(%r, 'a', encoding='utf-8').write('MODULE-LOADED\\n')\n"
        ) % (str(tmp / "server.py"), str(tmp / "mark.txt"))
        p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
        log = tmp / "데이터" / "실행로그.txt"
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        c.ok(p.returncode == 0 and (tmp / "mark.txt").exists(),
             "pythonw(stdout/stderr 없음) + updater 없음 → 그래도 모듈이 끝까지 로드된다",
             (p.stderr or "")[-300:])
        c.ok("업데이트 모듈 불러오기 실패" in text and "No module named 'updater'" in text,
             "그 실패가 데이터/실행로그.txt 에 남는다", text[-300:] if text else "로그 없음")

        # 이제 updater 를 넣고 같은 조건 — 로그가 남고, 임포트 오류가 없다
        (tmp / "updater.py").write_text("CURRENT_FALLBACK = None\n", encoding="utf-8")
        if log.exists():
            log.unlink()
        (tmp / "mark.txt").unlink(missing_ok=True)
        p2 = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
        text2 = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        c.ok(p2.returncode == 0 and (tmp / "mark.txt").exists(),
             "업데이터가 있으면 pythonw 조건에서도 정상 로드", (p2.stderr or "")[-300:])
        c.ok("업데이트 모듈 불러오기 실패" not in text2,
             "정상일 때는 실패 줄이 로그에 없다", text2[-200:])
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)


# ---------------------------------------------------------------- D. payload
def check_payload_pth(c):
    embed = DESKTOP / "assets" / "python-embed.zip"
    import zipfile
    with zipfile.ZipFile(embed) as z:
        names = [n for n in z.namelist() if n.endswith("._pth")]
        orig = z.read(names[0]).decode("utf-8", "replace") if names else ""
    c.ok(names and ".." not in [ln.strip() for ln in orig.splitlines()],
         "내장 파이썬 원본 ._pth 에는 '..' 가 없다 (문제의 조건 그 자체)", repr(orig))

    import build_setup
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pth156-"))
    try:
        with zipfile.ZipFile(embed) as z:
            z.extractall(tmp / "python")
        changed = build_setup.ensure_pth_parent(tmp / "python")
        pth = tmp / "python" / names[0]
        lines = [ln.strip() for ln in pth.read_text(encoding="utf-8").splitlines()]
        c.ok(".." in lines, "보강 뒤 ._pth 에 '..' 가 있다", repr(pth.read_text(encoding="utf-8")))
        c.ok(names[0] in changed, "보강한 파일을 알려 준다", str(changed))
        # 두 번째 호출은 아무것도 바꾸지 않는다 (idempotent)
        again = build_setup.ensure_pth_parent(tmp / "python")
        c.ok(again == [], "이미 '..' 가 있으면 다시 쓰지 않는다", str(again))
        c.ok(len([ln for ln in lines if ln == ".."]) == 1, ".. 줄은 하나만", str(lines))
        c.ok("python312.zip" in lines and "." in lines,
             "기존 항목(python312.zip, .)은 그대로", str(lines))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_real_payload(c):
    """실제 설치본 payload — build_setup.prepare_payload 가 만든 python/python312._pth."""
    import build_setup
    try:
        build_setup.prepare_payload("", "")
    except SystemExit as e:
        c.ok(False, "prepare_payload 가 payload 를 만든다", str(e))
        return
    except Exception as e:  # noqa: BLE001
        c.ok(False, "prepare_payload 가 payload 를 만든다", "%s: %s" % (type(e).__name__, e))
        return
    payload = build_setup.PAYLOAD
    pths = sorted((payload / "python").glob("*._pth"))
    c.ok(bool(pths), "payload/python 안에 ._pth 가 있다", str(pths))
    if not pths:
        return
    lines = [ln.strip() for ln in pths[0].read_text(encoding="utf-8").splitlines()]
    c.ok(".." in lines, "payload 의 ._pth 에 '..' 가 들어간다", str(lines))
    server = payload / "server.py"
    srv = server.read_text(encoding="utf-8") if server.exists() else ""
    c.ok(('APP_VERSION = "' + APPVER + '"') in srv, "payload 의 server.py 가 " + APPVER, srv[:80])
    c.ok((payload / "updater.py").exists(), "payload 에 updater.py 가 함께 들어간다")
    c.ok(server.exists() and "sys.path.insert(0, HERE)" in srv,
         "payload 의 server.py 에 sys.path 보강이 들어 있다")


def main():
    c = Checker()
    print("A. server.py 순서 (정적)")
    check_server_order(c)
    print("\nB. 격리 모드 (python -I = Windows ._pth 조건)")
    check_isolated_import(c)
    check_isolated_server(c)
    print("\nC. pythonw.exe 흉내 (stdout/stderr 없음)")
    check_pythonw_without_updater(c)
    print("\nD. 설치본 payload 의 sys.path")
    check_payload_pth(c)
    check_real_payload(c)
    return 0 if c.summary() else 1


if __name__ == "__main__":
    sys.exit(main())
