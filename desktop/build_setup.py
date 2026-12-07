#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""설치형(Setup.exe) 만들기 — NSIS(리눅스에서도 빌드 가능) + 내장 파이썬.

    python3 build_setup.py [--client-id …] [--client-secret …]

만드는 것
  dist/Nurungji-Diary-PC-Setup-v1.3.0.exe   ← 설치형 (바탕화면·시작 메뉴 바로가기, 제거 프로그램)
  dist/Nurungji-Diary-PC-v1.3.0.zip         ← 무설치 포터블

설치 위치: %LOCALAPPDATA%\\NurungjiDiary  (파이썬 내장 → PC 에 파이썬이 없어도 실행)
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "src" if (HERE / "src").exists() else HERE
# 버전은 build_pc.py 한 곳에서만 정한다 — 설치형·포터블·APK 가 같은 번호를 쓴다 (v1.3.5)
sys.path.insert(0, str(HERE))
import build_pc as _build_pc
VERSION = _build_pc.VERSION
BUILD = HERE / "build" / "setup"
PAYLOAD = BUILD / "payload"
DIST = HERE / "dist"
NSIS_ROOT = pathlib.Path("/workspace/.nsis/root")
NSISDIR = NSIS_ROOT / "usr" / "share" / "nsis"
MAKENSIS = NSIS_ROOT / "usr" / "bin" / "makensis"


def make_icon(path):
    """diary.ico — 크림색 종이 + 초록 잎 + '누' (PIL)"""
    import build_pc  # 같은 폴더의 빌드 스크립트 (기본 www 경로를 알려 준다)
    from PIL import Image, ImageDraw, ImageFont
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8, 8, size - 8, size - 8], radius=52, fill=(251, 246, 236, 255),
                        outline=(203, 191, 166, 255), width=6)
    # 종이 줄
    for i, y in enumerate(range(150, 210, 14)):
        d.line([(46, y), (size - 46, y)], fill=(228, 217, 196, 255), width=4)
    # 잎
    d.ellipse([64, 40, 150, 118], fill=(47, 107, 99, 255))
    d.ellipse([120, 70, 200, 140], fill=(110, 143, 90, 255))
    d.line([(70, 130), (150, 60)], fill=(47, 107, 99, 255), width=6)
    # 글자
    font = None
    for cand in [HERE.parent / "app" / "src" / "main" / "assets" / "www" / "fonts" / "BMJUA_ttf.ttf",
                 HERE.parent / "weekly-diary-app" / "app" / "src" / "main" / "assets" / "www" / "fonts" / "BMJUA_ttf.ttf",
                 build_pc.DEFAULT_WWW / "fonts" / "BMJUA_ttf.ttf"]:
        if cand.exists():
            font = ImageFont.truetype(str(cand), 104)
            break
    if font:
        d.text((size / 2, 205), "누", font=font, fill=(142, 78, 47, 255), anchor="mm")
    img.save(path, format="ICO", sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("  아이콘:", path)


def ensure_pth_parent(py):
    """내장 파이썬의 *._pth 에 '..'(설치 폴더) 를 넣는다 (v1.5.6).

    python312._pth 가 있으면 스크립트($INSTDIR\\server.py)가 있는 폴더는 sys.path 에
    자동으로 들어가지 않는다 → `import updater` 가 ModuleNotFoundError 로 죽고,
    pythonw.exe 에서는 아무 표시 없이 종료됐다. server.py 도 직접 sys.path 에 넣지만
    설치본 쪽에도 이중 안전장치를 둔다. 이미 있으면 건드리지 않는다.
    """
    changed = []
    for pth in sorted(pathlib.Path(py).glob("*._pth")):
        text = pth.read_text(encoding="utf-8", errors="replace")
        lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
        if ".." in lines:
            continue
        if text and not text.endswith("\n"):
            text += "\n"
        text += "..\n"
        pth.write_text(text, encoding="utf-8")
        changed.append(pth.name)
        print("  sys.path 보강:", pth.name, "← ..")
    return changed


def prepare_payload(client_id, client_secret, www=None):
    if BUILD.exists():
        shutil.rmtree(BUILD)
    PAYLOAD.mkdir(parents=True)
    # 1) 화면 + 동기화 + 서버 (포터블과 같은 내용)
    sys.path.insert(0, str(HERE))
    import build_pc  # 같은 폴더의 빌드 스크립트 재사용
    out = build_pc.build(argparse.Namespace(www=str(www or build_pc.DEFAULT_WWW), out=str(BUILD / "pkg"),
                                           client_id=client_id, client_secret=client_secret))
    pkg = BUILD / "pkg" / build_pc.FOLDER
    for item in pkg.iterdir():
        if item.is_dir():
            shutil.copytree(item, PAYLOAD / item.name)
        else:
            shutil.copy2(item, PAYLOAD / item.name)
    # 2) 내장 파이썬
    embed = HERE / "assets" / "python-embed.zip"
    if not embed.exists():
        sys.exit("assets/python-embed.zip 이 없습니다 (내장 파이썬)")
    py = PAYLOAD / "python"
    with zipfile.ZipFile(embed) as z:
        z.extractall(py)
    ensure_pth_parent(py)
    print("  내장 파이썬:", len(list(py.iterdir())), "개 파일")
    # 3) 아이콘
    make_icon(PAYLOAD / "diary.ico")
    return out


NSIS_TEMPLATE = r"""
Unicode true
!include "MUI2.nsh"

!define APPNAME "누룽지 다이어리"
!define APPVER "%(version)s"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\NurungjiDiary"

Name "${APPNAME}"
OutFile "%(outfile)s"
InstallDir "$LOCALAPPDATA\NurungjiDiary"
InstallDirRegKey HKCU "${REGKEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "누룽지 주간 다이어리 · Windows PC"

!define MUI_ICON "%(icon)s"
!define MUI_UNICON "%(icon)s"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "지금 누룽지 다이어리 열기"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_NOREBOOTSUPPORT

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "%(license)s"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Korean"
!insertmacro MUI_LANGUAGE "English"

Function LaunchApp
  Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\server.py"'
FunctionEnd

Section "누룽지 다이어리" SecMain
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "%(files)s\*.*"

  CreateShortcut "$DESKTOP\누룽지 다이어리.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\server.py"' "$INSTDIR\diary.ico" 0 SW_SHOWNORMAL "" "누룽지 주간 다이어리"
  CreateDirectory "$SMPROGRAMS\누룽지 다이어리"
  CreateShortcut "$SMPROGRAMS\누룽지 다이어리\누룽지 다이어리.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\server.py"' "$INSTDIR\diary.ico" 0 SW_SHOWNORMAL "" "누룽지 주간 다이어리"
  CreateShortcut "$SMPROGRAMS\누룽지 다이어리\진단용(콘솔) 실행.lnk" "$INSTDIR\python\python.exe" '"$INSTDIR\server.py"'
  CreateShortcut "$SMPROGRAMS\누룽지 다이어리\읽어보기.lnk" "$INSTDIR\읽어보기.txt"
  CreateShortcut "$SMPROGRAMS\누룽지 다이어리\제거.lnk" "$INSTDIR\Uninstall.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${APPVER}"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "ju78young"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\diary.ico"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\누룽지 다이어리.lnk"
  Delete "$SMPROGRAMS\누룽지 다이어리\누룽지 다이어리.lnk"
  Delete "$SMPROGRAMS\누룽지 다이어리\진단용(콘솔) 실행.lnk"
  Delete "$SMPROGRAMS\누룽지 다이어리\읽어보기.lnk"
  Delete "$SMPROGRAMS\누룽지 다이어리\제거.lnk"
  RMDir "$SMPROGRAMS\누룽지 다이어리"

  Delete "$INSTDIR\www\*.*"
  RMDir /r "$INSTDIR\www"
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\server.py"
  Delete "$INSTDIR\updater.py"
  Delete "$INSTDIR\config.json"
  Delete "$INSTDIR\읽어보기.txt"
  Delete "$INSTDIR\diary.ico"
  Delete "$INSTDIR\Uninstall.exe"
  ; 기록(데이터 폴더)은 지우지 않는다 — 다시 설치하면 그대로 이어진다
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${REGKEY}"
SectionEnd
"""


def make_license():
    path = BUILD / "license.txt"
    path.write_text(
        "누룽지 다이어리 · Windows PC\n\n"
        "이 프로그램은 개인용 다이어리입니다.\n"
        "· 기록은 이 PC(브라우저 저장소)와 사용자의 구글 드라이브에만 저장됩니다.\n"
        "· 설치 폴더의 '데이터' 폴더에 JSON 사본이 자동으로 남습니다.\n"
        "· 제거할 때도 '데이터' 폴더의 기록은 지우지 않습니다.\n\n"
        "계속하려면 [동의함]을 눌러 주세요.\n", encoding="utf-8")
    return path


def build_setup(client_id, client_secret, www=None):
    prepare_payload(client_id, client_secret, www)
    DIST.mkdir(parents=True, exist_ok=True)
    out_exe = DIST / ("Nurungji-Diary-PC-Setup-v%s.exe" % VERSION)
    nsi = BUILD / "installer.nsi"
    nsi.write_text(NSIS_TEMPLATE % {
        "version": VERSION,
        "outfile": str(out_exe),
        "icon": str(PAYLOAD / "diary.ico"),
        "files": str(PAYLOAD),
        "license": str(make_license()),
    }, encoding="utf-8")
    env = dict(os.environ)
    env["NSISDIR"] = str(NSISDIR)
    r = subprocess.run([str(MAKENSIS), "-V2", str(nsi)], env=env, capture_output=True, text=True)
    print(r.stdout[-800:])
    if r.returncode != 0:
        print(r.stderr[-1500:])
        sys.exit("NSIS 빌드 실패")
    # 포터블도 dist 로 복사
    import build_pc
    zip_path = build_pc.build(argparse.Namespace(www=str(www or build_pc.DEFAULT_WWW), out=str(BUILD / "pkg2"),
                                                client_id=client_id, client_secret=client_secret))
    target_zip = DIST / zip_path.name
    shutil.copy2(zip_path, target_zip)
    print("설치형 : %s (%.1f MB)" % (out_exe, out_exe.stat().st_size / 1048576))
    print("포터블 : %s (%.1f MB)" % (target_zip, target_zip.stat().st_size / 1048576))
    return out_exe, target_zip


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-id", default="")
    ap.add_argument("--client-secret", default="")
    ap.add_argument("--www", default="")
    a = ap.parse_args()
    build_setup(a.client_id, a.client_secret, a.www or None)
