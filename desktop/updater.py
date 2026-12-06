# -*- coding: utf-8 -*-
"""누룽지 다이어리 · PC(Windows) 업데이트 확인·내려받기·적용 (v1.5.5)

  · GitHub `ju78young/Diary` 의 최신 릴리즈(releases/latest)를 봅니다.
  · 지금 버전보다 새 버전이면
      설치형 → Nurungji-Diary-PC-Setup-vX.Y.Z.exe  (조용히 덮어 설치)
      포터블 → Nurungji-Diary-PC-vX.Y.Z.zip        (폴더를 새 판으로 바꿔 넣기)
    를 임시 폴더(%TEMP%\\NurungjiDiary-update)에 받습니다.
  · 릴리즈에 적힌 크기·SHA-256 과 맞는지 확인한 뒤에만 설치합니다.
  · 설치는 다이어리(server.py)가 끝난 뒤에 하도록 도우미 스크립트를 띄워 두고,
    다이어리는 스스로 종료합니다. 도우미가 설치를 마치고 다이어리를 다시 켭니다.
  · config.json(구글 클라이언트 보안 비밀)과 데이터 폴더는 덮어쓰지 않습니다.
    — 개인용 설치본이 공개용 설치 파일로 바뀌어도 폰↔PC 동기화 설정이 살아 있게.
"""
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

REPO = "ju78young/Diary"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
PAGE_LATEST = "https://github.com/%s/releases/latest" % REPO
APP_ID = "nurungji-diary-pc"

INSTALLER_RE = re.compile(r"^Nurungji-Diary-PC-Setup-v[\d.]+\.exe$", re.I)
PORTABLE_RE = re.compile(r"^Nurungji-Diary-PC-v[\d.]+\.zip$", re.I)


# ---------------------------------------------------------------- 버전
def parse_version(text):
    """'v1.5.10' · '1.5' → (1, 5, 10) · (1, 5) / 읽을 수 없으면 ()"""
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:4])


def is_newer(latest, current):
    """latest 가 current 보다 새 버전인가 — 잘린 자리는 0 으로 본다"""
    a, b = parse_version(latest), parse_version(current)
    if not a or not b:
        return False
    n = max(len(a), len(b))
    a += (0,) * (n - len(a))
    b += (0,) * (n - len(b))
    return a > b


# ---------------------------------------------------------------- 릴리즈 읽기
def _ssl_context():
    """인증서 오류 방지 — 있으면 certifi, 없으면 시스템 기본(윈도우 인증서 저장소)"""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        try:
            return ssl.create_default_context()
        except Exception:
            return None


def _open(url, timeout=10.0, headers=None):
    req = urllib.request.Request(url, headers=dict({
        "User-Agent": "%s/%s (+%s)" % (APP_ID, CURRENT_FALLBACK, PAGE_LATEST),
        "Accept": "application/vnd.github+json",
    }, **(headers or {})))
    ctx = _ssl_context()
    if ctx is None:
        return urllib.request.urlopen(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout, context=ctx)


CURRENT_FALLBACK = "0.0.0"


def api_url():
    """시험·점검 때만 바꾼다 (환경변수 NURUNGJI_UPDATE_API)"""
    return os.environ.get("NURUNGJI_UPDATE_API") or API_LATEST


def normalize(payload):
    """GitHub 응답 → 화면에서 쓰기 좋은 모양 (digest 는 'sha256:…')"""
    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    assets = []
    for a in payload.get("assets") or []:
        if not isinstance(a, dict):
            continue
        digest = str(a.get("digest") or "")
        assets.append({
            "name": a.get("name") or "",
            "url": a.get("browser_download_url") or "",
            "size": int(a.get("size") or 0),
            "sha256": digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else "",
        })
    return {
        "tag": tag,
        "version": ".".join(str(x) for x in parse_version(tag)) or tag.lstrip("v"),
        "name": payload.get("name") or tag,
        "notes": payload.get("body") or "",
        "page": payload.get("html_url") or PAGE_LATEST,
        "assets": assets,
        "published": payload.get("published_at") or "",
    }


def fetch_latest(timeout=8.0):
    """GitHub 최신 릴리즈 — 실패하면 예외"""
    with _open(api_url(), timeout=timeout) as r:
        payload = json.loads(r.read().decode("utf-8", "replace"))
    info = normalize(payload)
    if not info["version"]:
        raise RuntimeError("최신 릴리즈에서 버전을 읽지 못했습니다.")
    return info


def pick_asset(assets, installed):
    """지금 실행 방식에 맞는 파일 — 설치형은 Setup.exe, 포터블은 zip"""
    items = [a for a in (assets or []) if a.get("name") and a.get("url")]
    if installed:
        want = [a for a in items if INSTALLER_RE.match(a["name"])]
    else:
        want = [a for a in items if PORTABLE_RE.match(a["name"])]
    return want[0] if want else None


def pick_apk(assets):
    """안드로이드 앱이 참고하는 APK (공개 릴리즈 이름: Nurungji-Weekly-Diary-vX.Y.Z-debug.apk)"""
    items = [a for a in (assets or []) if a.get("name", "").lower().endswith(".apk")]
    return items[0] if items else None


# ---------------------------------------------------------------- 실행 방식
def is_installed(base=None):
    """설치형인가 — 설치본에는 내장 파이썬(python\\pythonw.exe)이 함께 들어 있다"""
    base = base or os.path.dirname(os.path.abspath(__file__))
    return os.path.isfile(os.path.join(base, "python", "pythonw.exe")) or \
        os.path.isfile(os.path.join(base, "python", "python.exe"))


def python_exe(base=None, windowless=True):
    """이 앱을 다시 켤 때 쓸 파이썬 — 내장 파이썬이 있으면 그것"""
    base = base or os.path.dirname(os.path.abspath(__file__))
    for name in (("pythonw.exe", "python.exe") if windowless else ("python.exe", "pythonw.exe")):
        p = os.path.join(base, "python", name)
        if os.path.isfile(p):
            return p
    exe = sys.executable or ""
    if windowless and exe.lower().endswith("python.exe"):
        cand = exe[:-len("python.exe")] + "pythonw.exe"
        if os.path.isfile(cand):
            return cand
    return exe


# ---------------------------------------------------------------- 내려받기
def update_dir():
    """설치 폴더 '밖' 에 받는다 — 설치 프로그램이 설치 폴더 파일을 정리할 때 지워지지 않게"""
    for cand in (os.path.join(tempfile.gettempdir(), "NurungjiDiary-update"),
                 os.path.join(os.path.expanduser("~"), "NurungjiDiary-update")):
        try:
            os.makedirs(cand, exist_ok=True)
            probe = os.path.join(cand, ".쓰기확인")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
            return cand
        except Exception:
            continue
    return os.path.join(tempfile.gettempdir(), "NurungjiDiary-update")


def sha256_file(path, chunk=1048576):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def download(url, dest, progress=None, timeout=60.0, chunk=262144):
    """파일 받기 — .part 로 받고 끝나면 이름을 바꾼다(중간에 끊겨도 안전)"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    got = 0
    total = 0
    try:
        with _open(url, timeout=timeout, headers={"Accept": "*/*"}) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while True:
                b = r.read(chunk)
                if not b:
                    break
                f.write(b)
                got += len(b)
                if progress:
                    progress(got, total)
    except Exception:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    if total and got != total:
        try:
            os.remove(part)
        except OSError:
            pass
        raise RuntimeError("내려받은 크기가 맞지 않습니다 (%d/%d바이트)" % (got, total))
    os.replace(part, dest)
    return dest


def verify_file(path, size=0, sha256="", kind=""):
    """내려받은 파일이 릴리즈 기록과 맞는가 → (맞음, 사유)

    · 크기·SHA-256 이 둘 다 없으면 설치하지 않는다 (공개 릴리즈는 늘 digest 를 준다)
    · 설치형은 MZ, 포터블은 PK 로 시작하는지도 본다
    """
    if not os.path.isfile(path):
        return False, "내려받은 파일이 없습니다"
    got_size = os.path.getsize(path)
    if size and got_size != int(size):
        return False, "크기가 다릅니다 (기록 %d / 받은 %d)" % (int(size), got_size)
    if sha256:
        got = sha256_file(path)
        if got.lower() != str(sha256).lower():
            return False, "SHA-256 이 다릅니다 (기록 %s… / 받은 %s…)" % (str(sha256)[:12], got[:12])
    elif not size:
        return False, "릴리즈에 크기·SHA-256 기록이 없어 확인할 수 없습니다"
    try:
        with open(path, "rb") as f:
            head = f.read(4)
    except Exception as e:
        return False, "파일을 읽지 못했습니다 (%s)" % e
    if kind == "installer" and not head.startswith(b"MZ"):
        return False, "설치 파일 형식이 아닙니다"
    if kind == "portable" and not head.startswith(b"PK"):
        return False, "압축 파일 형식이 아닙니다"
    return True, "크기·SHA-256 확인" if sha256 else "크기 확인"


def url_allowed(url, mode):
    """깃허브 이 저장소의 릴리즈 파일 주소만 받는다 (임의 실행 방지)"""
    url = str(url or "").strip()
    prefix = "https://github.com/%s/releases/download/" % REPO
    if not url.startswith(prefix):
        return False
    name = url.rsplit("/", 1)[-1].split("?")[0]
    if mode == "installer":
        return bool(INSTALLER_RE.match(name))
    if mode == "portable":
        return bool(PORTABLE_RE.match(name))
    return False


# ---------------------------------------------------------------- 적용
def safe_extract(zip_path, dest):
    """압축을 풀되 폴더 밖으로 나가는 경로(../)는 건너뛴다"""
    os.makedirs(dest, exist_ok=True)
    root = os.path.realpath(dest)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            target = os.path.realpath(os.path.join(dest, info.filename))
            if not (target == root or target.startswith(root + os.sep)):
                continue
            z.extract(info, dest)
    return dest


APPLY_SCRIPT = r'''# -*- coding: utf-8 -*-
"""누룽지 다이어리 업데이트 도우미 — 다이어리가 끝난 뒤 설치하고 다시 켠다."""
import os, shutil, subprocess, sys, time

def log(base, text):
    try:
        os.makedirs(os.path.join(base, "데이터"), exist_ok=True)
        with open(os.path.join(base, "데이터", "업데이트기록.txt"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:
        pass

def alive(pid):
    if pid <= 0:
        return False
    if os.name != "nt":
        # 점검 환경(리눅스) — 좀비는 이미 끝난 것으로 본다
        try:
            with open("/proc/%d/stat" % pid, "r") as f:
                state = f.read().rsplit(")", 1)[-1].split()[0]
            return state != "Z"
        except Exception:
            return False
    try:
        out = subprocess.check_output(["tasklist", "/FI", "PID eq %d" % pid],
                                      creationflags=0x08000000, timeout=15)
        text = out.decode("cp949", "replace") + out.decode("utf-8", "replace")
        return str(pid) in text and "No tasks" not in text
    except Exception:
        return False

def start_app(base, python, server):
    try:
        if not os.path.isfile(python):
            python = sys.executable
        subprocess.Popen([python, server], cwd=base, close_fds=True)
        log(base, "다이어리를 다시 켰습니다")
    except Exception as e:
        log(base, "다시 켜지 못했습니다: %s" % e)

def main():
    base, python, server = sys.argv[1], sys.argv[2], sys.argv[3]
    pid, mode, file = int(sys.argv[4]), sys.argv[5], sys.argv[6]
    config = sys.argv[7] if len(sys.argv) > 7 else ""
    end = time.time() + 120
    log(base, "업데이트 시작 (%s)" % mode)
    while time.time() < end and alive(pid):
        time.sleep(0.5)
    time.sleep(1.0)
    if mode == "installer":
        try:
            # /CLOSEAPPLICATIONS 를 쓰지 않는다 — 다른 프로세스를 닫지 않고, 이미 이 앱만 기다린 뒤 덮어쓴다.
            r = subprocess.run([file, "/VERYSILENT", "/NOCLOSEAPPLICATIONS", "/SUPPRESSMSGBOXES",
                                "/NORESTART"], timeout=600)
            log(base, "설치 프로그램 종료 코드 %s" % r.returncode)
            if r.returncode == 0:
                try:
                    os.remove(file)
                    log(base, "내려받은 설치 파일을 정리했습니다")
                except OSError:
                    pass
        except Exception as e:
            log(base, "설치 실패: %s" % e)
    elif mode == "portable":
        try:
            src = os.path.join(os.path.dirname(file), "extracted")
            # 압축 안에 '누룽지 다이어리 PC' 폴더 하나만 있으면 그 안이 설치 폴더 내용이다
            subs = [n for n in os.listdir(src) if os.path.isdir(os.path.join(src, n))]
            files = [n for n in os.listdir(src) if os.path.isfile(os.path.join(src, n))]
            if len(subs) == 1 and not files:
                src = os.path.join(src, subs[0])
            keep = {"데이터", "config.json"}
            for name in os.listdir(src):
                s = os.path.join(src, name)
                d = os.path.join(base, name)
                if name in keep:
                    continue
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)
            log(base, "새 판 파일을 덮어썼습니다")
            shutil.rmtree(src, ignore_errors=True)
            try: os.remove(file)
            except OSError: pass
        except Exception as e:
            log(base, "파일 바꾸기 실패: %s" % e)
    # 개인용 설정(구글 보안 비밀)은 새 설치 파일이 덮어썼을 수 있어 되돌려 놓는다
    try:
        if config and os.path.isfile(config):
            cfg = os.path.join(base, "config.json")
            if os.path.abspath(config) != os.path.abspath(cfg):
                shutil.copy2(config, cfg)
                log(base, "config.json 을 되살렸습니다")
    except Exception as e:
        log(base, "config.json 되살리기 실패: %s" % e)
    start_app(base, python, server)
    # 도우미 자신을 임시 폴더에 남기지 않는다
    try: os.remove(os.path.abspath(__file__))
    except OSError: pass

if __name__ == "__main__":
    main()
'''


PS_APPLY_SCRIPT = r'''# -*- coding: utf-8 -*-
# 누룽지 다이어리 업데이트 도우미 (v1.5.5) — 다이어리가 끝난 뒤 설치하고 다시 켠다.
# 설치 폴더 밖(임시 폴더)에서 도는 PowerShell 이라, 설치 프로그램의 /CLOSEAPPLICATIONS 에
# 자기 자신이 닫히지 않는다.
param([string]$Base, [string]$Python, [string]$Server, [int]$ProcessId, [string]$Mode,
      [string]$Target, [string]$Config, [string]$Log, [string]$Extract)
$ErrorActionPreference = 'Continue'
function Write-Log($m) {
  try { Add-Content -LiteralPath $Log -Value ('[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -Encoding UTF8 } catch { }
}
Write-Log ("업데이트 시작 ({0})" -f $Mode)
$end = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $end) {
  if (-not (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)) { break }
  Start-Sleep -Milliseconds 500
}
Start-Sleep -Seconds 1
if ($Mode -eq 'installer') {
  try {
    # /CLOSEAPPLICATIONS 를 쓰지 않는다 — 설치기가 설치 폴더의 다른 프로세스까지 닫는 일을 막고,
    # 오직 이 다이어리(server.py)가 끝나기를 기다린 뒤 덮어쓴다.
    $p = Start-Process -FilePath $Target -ArgumentList '/VERYSILENT','/NOCLOSEAPPLICATIONS','/SUPPRESSMSGBOXES','/NORESTART' -Wait -PassThru
    Write-Log ("설치 프로그램 종료 코드 {0}" -f $p.ExitCode)
    if ($p.ExitCode -eq 0) {
      try { Remove-Item -LiteralPath $Target -Force; Write-Log '내려받은 설치 파일을 정리했습니다' } catch { }
    }
  } catch { Write-Log ("설치 실패: {0}" -f $_.Exception.Message) }
} elseif ($Mode -eq 'portable') {
  try {
    $src = $Extract
    $subs = @(Get-ChildItem -LiteralPath $src -Directory)
    $files = @(Get-ChildItem -LiteralPath $src -File)
    if ($subs.Count -eq 1 -and $files.Count -eq 0) { $src = $subs[0].FullName }
    Get-ChildItem -LiteralPath $src -Force | Where-Object { $_.Name -ne '데이터' -and $_.Name -ne 'config.json' } | ForEach-Object {
      $dst = Join-Path $Base $_.Name
      if ($_.PSIsContainer) {
        if (Test-Path -LiteralPath $dst) {
          Get-ChildItem -LiteralPath $_.FullName -Force | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force }
        } else {
          Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force
        }
      } else {
        Copy-Item -LiteralPath $_.FullName -Destination $dst -Force
      }
    }
    Write-Log '새 판 파일을 덮어썼습니다'
    try { Remove-Item -LiteralPath (Join-Path (Split-Path -Parent $Target) 'extracted') -Recurse -Force } catch { }
    try { Remove-Item -LiteralPath $Target -Force } catch { }
  } catch { Write-Log ("파일 바꾸기 실패: {0}" -f $_.Exception.Message) }
}
if ($Config -and (Test-Path -LiteralPath $Config)) {
  try {
    Copy-Item -LiteralPath $Config -Destination (Join-Path $Base 'config.json') -Force
    Write-Log 'config.json 을 되살렸습니다'
  } catch { Write-Log ("config.json 되살리기 실패: {0}" -f $_.Exception.Message) }
}
try {
  Start-Process -FilePath $Python -ArgumentList ('"{0}"' -f $Server) -WorkingDirectory $Base
  Write-Log '다이어리를 다시 켰습니다'
} catch { Write-Log ("다시 켜지 못했습니다: {0}" -f $_.Exception.Message) }
# 도우미 자신도 임시 폴더에 남기지 않는다
Start-Sleep -Milliseconds 500
try { Remove-Item -LiteralPath $PSCommandPath -Force } catch { }
'''


def _prepare_ps(mode, file, base, pid, config_backup):
    """윈도우 — 설치 폴더 밖의 PowerShell 도우미 (설치 프로그램이 닫지 못한다)"""
    folder = os.path.dirname(os.path.abspath(file))
    helper = os.path.join(folder, "apply_update.ps1")
    log = os.path.join(base, "데이터", "업데이트기록.txt")
    try:
        os.makedirs(os.path.dirname(log), exist_ok=True)
    except Exception:
        pass
    with open(helper, "w", encoding="utf-8-sig") as f:
        f.write(PS_APPLY_SCRIPT)
    py = python_exe(base, windowless=True)
    args = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", helper, "-Base", base, "-Python", py, "-Server", os.path.join(base, "server.py"),
            "-ProcessId", str(pid), "-Mode", mode, "-Target", os.path.abspath(file),
            "-Config", os.path.abspath(config_backup) if config_backup else "", "-Log", log,
            "-Extract", os.path.join(folder, "extracted")]
    try:
        subprocess.Popen(args, cwd=folder, close_fds=True,
                         creationflags=0x00000008 | 0x00000200)
    except Exception as e:
        return False, "업데이트 도우미를 시작하지 못했습니다: %s" % e
    return True, "다이어리를 다시 켜며 업데이트합니다"


def prepare_apply(mode, file, base=None, pid=None, config_backup=""):
    """다이어리가 끝난 뒤 설치할 도우미를 띄운다 → (ok, 사유)

    base: 설치 폴더, file: 내려받은 설치 파일(설치형) 또는 zip(포터블)
    윈도우에서는 PowerShell(설치 폴더 밖), 그 밖(점검 환경)에서는 같은 일을 하는 파이썬 도우미.
    """
    base = base or os.path.dirname(os.path.abspath(__file__))
    pid = int(pid if pid is not None else os.getpid())
    if os.name == "nt":
        return _prepare_ps(mode, file, base, pid, config_backup)
    folder = os.path.dirname(os.path.abspath(file))
    helper = os.path.join(folder, "apply_update.py")
    with open(helper, "w", encoding="utf-8") as f:
        f.write(APPLY_SCRIPT)
    py = python_exe(base, windowless=True)
    args = [py, helper, base, py, os.path.join(base, "server.py"), str(pid), mode,
            os.path.abspath(file), os.path.abspath(config_backup) if config_backup else ""]
    try:
        subprocess.Popen(args, cwd=folder, close_fds=True)
    except Exception as e:
        return False, "업데이트 도우미를 시작하지 못했습니다: %s" % e
    return True, "다이어리를 다시 켜며 업데이트합니다"


def cleanup_old(folder=None, days=3):
    """오래된 내려받기 파일 정리 (실패해도 그냥 넘어간다)"""
    folder = folder or update_dir()
    cutoff = time.time() - days * 86400
    try:
        for name in os.listdir(folder):
            p = os.path.join(folder, name)
            try:
                if os.path.getmtime(p) < cutoff:
                    if os.path.isdir(p):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        os.remove(p)
            except OSError:
                pass
    except OSError:
        pass
