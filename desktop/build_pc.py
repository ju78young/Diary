#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
누룽지 다이어리 · Windows PC 패키지 빌드

    python3 build_pc.py                       # PC 패키지(Nurungji-Diary-PC.zip) 만들기
    python3 build_pc.py --client-id XXX --client-secret YYY

하는 일
  1. 앱 화면(app/src/main/assets/www)을 build/누룽지 다이어리 PC/www 로 복사
  2. PC 판 전용 파일을 끼워 넣는다
        pc.css     — 넓은 화면 레이아웃 (폰 화면은 그대로)
        sync.js    — 폰 ↔ PC 구글 드라이브 동기화
  3. 실행기(server.py · 누룽지 다이어리 실행.bat)와 config.json 을 넣고
  4. dist/Nurungji-Diary-PC.zip 으로 묶는다.
"""
import re
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "src" if (HERE / "src").exists() else HERE     # 저장소 desktop/ 에서는 같은 폴더
# 앱 화면 폴더 — 저장소 안(desktop/)에서 돌 때와 작업 폴더에서 돌 때 모두 찾는다
_CANDIDATES = [
    HERE.parent / "app" / "src" / "main" / "assets" / "www",                    # 저장소/desktop/
    HERE.parent / "weekly-diary-app" / "app" / "src" / "main" / "assets" / "www",
]
DEFAULT_WWW = next((c for c in _CANDIDATES if (c / "app.js").exists()), _CANDIDATES[-1])
VERSION = "1.5.9"
FOLDER = "누룽지 다이어리 PC"


def patch_html(text):
    """pc.css · sync.js 를 끼워 넣는다 (여러 번 돌려도 한 번만)."""
    if 'href="pc.css"' not in text:
        text = text.replace(
            '<link rel="stylesheet" href="styles.css">',
            '<link rel="stylesheet" href="styles.css">\n<link rel="stylesheet" href="pc.css">'
        )
    if 'src="sync.js' not in text:
        if '<script src="app.js' in text:
            text = text.replace('<script src="app.js', '<script src="sync.js"></script>\n<script src="app.js', 1)
        else:
            text = text.replace("</body>", '<script src="sync.js"></script>\n</body>')
    return text


def patch_sync_js(text, client_id, client_secret):
    text = text.replace("__NURUNGJI_CLIENT_ID__", client_id or "")
    text = text.replace("__NURUNGJI_CLIENT_SECRET__", client_secret or "")
    # v1.5.9 — sync.js 의 BAKED(클라이언트 ID·보안 비밀)도 이 값으로 박는다.
    #   v1.5.6b 이후 자리표시자가 없어져 replace 가 빈손으로 지나가던 것을 고침 —
    #   개인용 PC 판이 클라이언트 ID 없이 나가면 동기화가 안 된다.
    text = re.sub(
        r"let BAKED = \{ clientId: '[^']*', clientSecret: '[^']*' \};",
        "let BAKED = { clientId: '%s', clientSecret: '%s' };" % (client_id or "", client_secret or ""),
        text, count=1)
    # v1.3.6 — sync.js 안의 버전도 build_pc.py 한 곳에서 온다(그동안 '1.3.0' 으로 박혀 있었다)
    text = re.sub(r"const VERSION = '[^']*';", "const VERSION = '%s';" % VERSION, text, count=1)
    return text


def patch_server_py(text):
    """설치본 server.py 의 APP_VERSION 도 이 파일의 VERSION 으로 맞춘다."""
    return re.sub(r'APP_VERSION = "[^"]*"', 'APP_VERSION = "%s"' % VERSION, text, count=1)


def readme(client_id):
    cid = client_id or "(config.json 에 넣어 주세요)"
    return f"""누룽지 다이어리 · Windows PC  v{VERSION}
==========================================

■ 실행
  · 설치형(Setup.exe)으로 설치했다면 → 바탕화면의 [누룽지 다이어리] 아이콘을 누르세요.
    (시작 메뉴 → 누룽지 다이어리 에도 있습니다. 검은 창 없이 조용히 열립니다.)
  · 무설치(zip)라면 → 압축을 푼 폴더에서 [누룽지 다이어리 실행.bat] 을 두 번 누릅니다.
  1) 창이 뜨면 잠시 뒤 다이어리 화면이 열립니다.
  2) 다이어리를 끄려면 설정 화면 맨 아래 [⏻ 다이어리 끄기] 를 누르세요.
     (무설치 판은 검은 창을 닫아도 됩니다. 다이어리 창만 닫아도 기록에는 문제가 없습니다.)

  · 파이썬(Python 3)이 없으면 처음 실행할 때 자동으로 설치를 시도합니다.
  · 브라우저는 Edge → Chrome 순서로 '앱 모드'로 뜹니다. 둘 다 없으면 기본 브라우저로 열립니다.
  · 주소는 http://127.0.0.1:8791 입니다. 이 주소는 이 PC 안에서만 열립니다.

■ 기록은 어디에 저장되나요
  · 평소 기록은 브라우저 저장소(IndexedDB)에 있고, 1분마다 자동으로
    [데이터\\누룽지_다이어리_로컬백업.json] 에 사본을 남깁니다.
  · PC 를 바꾸거나 브라우저 저장소를 지워도, 이 파일이 있으면 처음 열 때 되살립니다.
  · 백업 화면의 [내보내기] 로 손수 JSON 을 저장할 수도 있습니다.

■ 폰과 동기화 (구글 드라이브)
  · 백업 화면 → ☁️ 폰 ↔ PC 동기화 → [연결] → 구글 계정 선택 → 승인
  · 구글 드라이브에 '누룽지 다이어리 동기화' 폴더가 생기고, 그 안에
      nurungji_diary_sync.json (기록)
      nurungji_photo_<id>.jpg  (사진 한 장씩)
    이 쌓입니다. 폰 앱(1.3.0 이상)도 같은 폴더를 봅니다.
  · 자동: 다이어리를 열 때 · 고친 뒤 4초 · 창으로 돌아올 때 · 20초마다 확인
  · 수동: [지금 동기화]
  · 같은 날짜를 폰과 PC 에서 동시에 고치면 '나중에 고친 쪽'이 남습니다.
  · 클라이언트 ID·보안 비밀은 이 폴더의 config.json 에 들어 있습니다(설정 화면 고급 칸에서도 바꿀 수 있어요).
    폰 앱(v1.3.0 이상)과 PC 가 **같은 클라이언트 ID** 를 써야 서로의 파일이 보입니다.
    폰 앱의 [설정 → 백업 → ☁️ 폰 ↔ PC 동기화 → 고급] 에 config.json 의
    `clientSecret`(GOCSPX-…) 값을 한 번만 붙여넣으면 폰도 연결됩니다.
    ※ 이 config.json 은 이 PC 안에만 두세요. 공개된 곳(깃허브 등)에 올리면 안 됩니다.

■ 업데이트
  · 앱을 열면 새 버전이 있는지 조용히 한 번 확인하고, 있으면 위쪽에 [업데이트] 배너를 띄웁니다.
  · 설정 화면 맨 아래 [🔄 업데이트 확인] 으로 직접 확인할 수도 있습니다.
  · 내려받은 파일은 릴리즈의 크기·SHA-256 과 맞는지 확인한 뒤에만 설치하며,
    다이어리를 닫고 새 판으로 바꾼 뒤 스스로 다시 열립니다. 기록과 구글 동기화 설정은 그대로입니다.

■ 알아 두기
  · 계좌 캡처의 금액 자동 읽기(OCR)는 폰 앱에서만 됩니다. PC 에서는 직접 입력해 주세요.
  · PDF 저장은 브라우저 인쇄 창에서 'PDF로 저장'을 고르면 됩니다.
  · 창 크기를 바꾸면 종이 다이어리가 화면 폭에 맞춰 다시 그려집니다.
"""


def build(args):
    www_src = pathlib.Path(args.www).resolve()
    if not (www_src / "app.js").exists():
        sys.exit("앱 화면 폴더를 찾지 못했습니다: %s" % www_src)
    out_root = pathlib.Path(args.out).resolve() / FOLDER
    if out_root.exists():
        shutil.rmtree(out_root)
    (out_root / "www").mkdir(parents=True)

    for name in os.listdir(www_src):
        s = www_src / name
        d = out_root / "www" / name
        if s.is_dir():
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)

    # 상단 보조 줄 정리 (오늘·다이어리·설정 세 개만, 오늘은 크게) — 폰 앱과 같은 모양
    try:
        sys.path.insert(0, str(SRC.parent / "android_patch"))
        import ui_patch
        ui_patch.apply_all(out_root / "www")
    except Exception as e:
        print("  (상단 줄 패치 건너뜀: %s)" % e)

    # index.html 패치
    idx = out_root / "www" / "index.html"
    idx.write_text(patch_html(idx.read_text(encoding="utf-8")), encoding="utf-8")

    # PC 전용 파일
    shutil.copy2(SRC / "pc.css", out_root / "www" / "pc.css")
    # sync.js 에는 클라이언트 ID 만 박는다 (보안 비밀은 서버가 config.json 에서만 읽는다)
    sync_text = patch_sync_js((SRC / "sync.js").read_text(encoding="utf-8"), args.client_id, "")
    (out_root / "www" / "sync.js").write_text(sync_text, encoding="utf-8")

    shutil.copy2(SRC / "server.py", out_root / "server.py")
    # v1.5.5 — 자동 업데이트(확인·내려받기·설치 도우미)도 함께 넣는다
    shutil.copy2(SRC / "updater.py", out_root / "updater.py")
    # server.py 의 APP_VERSION · sync.js 의 VERSION 도 이 파일의 VERSION 하나로 맞춘다
    srv = out_root / "server.py"
    srv.write_text(patch_server_py(srv.read_text(encoding="utf-8")), encoding="utf-8")
    shutil.copy2(SRC / "누룽지 다이어리 실행.bat", out_root / "누룽지 다이어리 실행.bat")

    cfg = {
        "clientId": args.client_id or "",
        "clientSecret": args.client_secret or "",
        "port": 8791,
        "deviceName": "노트북",
    }
    (out_root / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_root / "읽어보기.txt").write_text(readme(args.client_id), encoding="utf-8")

    # zip
    zip_path = pathlib.Path(args.out).resolve() / ("Nurungji-Diary-PC-v%s.zip" % VERSION)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for root, dirs, files in os.walk(out_root):          # 패키지 폴더 안만 담는다
            for f in files:
                full = pathlib.Path(root) / f
                arc = full.relative_to(out_root.parent)
                z.write(full, str(arc))
    size = zip_path.stat().st_size
    print("패키지 : %s (%.1f MB)" % (zip_path, size / 1048576))
    print("폴더   : %s" % out_root)
    return zip_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--www", default=str(DEFAULT_WWW))
    ap.add_argument("--out", default=str(HERE / "build"))
    ap.add_argument("--client-id", default="")
    ap.add_argument("--client-secret", default="")
    args = ap.parse_args()
    build(args)


if __name__ == "__main__":
    main()
