#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
폰 앱(안드로이드)에 폰↔PC 동기화를 넣는 패치

    python3 apply_android.py --app /경로/weekly-diary-app --client-id XXX [--version 1.3.0]

하는 일 (여러 번 돌려도 안전)
  1. app/src/main/assets/www/sync.js 를 넣는다 (클라이언트 ID 를 박아 둔다)
  2. index.html 에 <script src="sync.js"></script> 를 app.js 뒤에 붙인다
  3. app/build.gradle.kts 의 versionName/versionCode 를 올린다
  4. app.js 의 APP_VERSION, WebAppBridge.kt 의 appVersion() 도 같이 맞춘다
"""
import argparse
import pathlib
import re
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
SYNC_JS = HERE / "sync.js" if (HERE / "sync.js").exists() else HERE.parent / "src" / "sync.js"


def bump_version(app_dir, version, code):
    path = app_dir / "app" / "build.gradle.kts"
    text = path.read_text(encoding="utf-8")
    text = re.sub(r'versionCode\s*=\s*\d+', "versionCode = %d" % code, text, count=1)
    text = re.sub(r'versionName\s*=\s*"[^"]*"', 'versionName = "%s"' % version, text, count=1)
    path.write_text(text, encoding="utf-8")
    print("  build.gradle.kts → versionName %s / versionCode %d" % (version, code))


def patch_js(app_dir, version):
    www = app_dir / "app" / "src" / "main" / "assets" / "www"
    appjs = www / "app.js"
    text = appjs.read_text(encoding="utf-8")
    new, n = re.subn(r"const APP_VERSION = '[^']*';", "const APP_VERSION = '%s';" % version, text, count=1)
    if n:
        appjs.write_text(new, encoding="utf-8")
        print("  app.js APP_VERSION → %s" % version)
    else:
        print("  app.js APP_VERSION 를 찾지 못했습니다 (그대로 둠)")


def patch_bridge(app_dir, version):
    path = app_dir / "app" / "src" / "main" / "java" / "com" / "nurungji" / "weeklydiary" / "WebAppBridge.kt"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(r'fun appVersion\(\): String = "[^"]*"', 'fun appVersion(): String = "%s"' % version, text, count=1)
    if n:
        path.write_text(new, encoding="utf-8")
        print("  WebAppBridge.appVersion → %s" % version)


def patch_html(app_dir):
    path = app_dir / "app" / "src" / "main" / "assets" / "www" / "index.html"
    text = path.read_text(encoding="utf-8")
    if re.search(r'src="sync\.js(\?[^"]*)?"', text):          # ?v=1.5.9 처럼 버전이 붙어 있어도 있다고 본다
        print("  index.html — 이미 들어 있음")
        return
    if '<script src="app.js"></script>' in text:
        text = text.replace('<script src="app.js"></script>',
                            '<script src="app.js"></script>\n<script src="sync.js"></script>')
    else:
        text = text.replace("</body>", '<script src="sync.js"></script>\n</body>')
    path.write_text(text, encoding="utf-8")
    print("  index.html → sync.js 추가")


def patch_baked(text, client_id, client_secret):
    """sync.js 의 BAKED(OAuth 클라이언트)를 이 빌드의 값으로 박는다 (v1.5.9).

    v1.5.6b 이후 sync.js 에서 __NURUNGJI_*__ 자리표시자가 사라져(빈 BAKED)
    기존 replace 만으로는 아무것도 들어가지 않았다 — 개인용 APK 에 클라이언트 ID·
    보안 비밀이 빠진 채로 빌드되어 폰 동기화가 조용히 실패할 수 있었다.
    """
    text = text.replace("__NURUNGJI_CLIENT_ID__", client_id or "")
    text = text.replace("__NURUNGJI_CLIENT_SECRET__", client_secret or "")
    text = re.sub(
        r"let BAKED = \{ clientId: '[^']*', clientSecret: '[^']*' \};",
        "let BAKED = { clientId: '%s', clientSecret: '%s' };" % (client_id or "", client_secret or ""),
        text, count=1)
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--client-id", default="")
    ap.add_argument("--client-secret", default="")
    ap.add_argument("--version", default="1.3.0")
    ap.add_argument("--code", type=int, default=17)
    args = ap.parse_args()
    app_dir = pathlib.Path(args.app).resolve()
    www = app_dir / "app" / "src" / "main" / "assets" / "www"
    if not (www / "app.js").exists():
        sys.exit("앱 폴더가 아닙니다: %s" % app_dir)
    print("폰 앱에 동기화 넣기:", app_dir)
    text = SYNC_JS.read_text(encoding="utf-8")
    text = patch_baked(text, args.client_id, args.client_secret)
    (www / "sync.js").write_text(text, encoding="utf-8")
    baked = re.search(r"let BAKED = \{ clientId: '([^']*)', clientSecret: '([^']*)' \};", text)
    print("  sync.js 복사 (%d bytes) · 클라이언트 ID %s · 보안 비밀 %s" % (
        len(text.encode("utf-8")),
        "있음" if (baked and baked.group(1)) else "없음",
        "있음" if (baked and baked.group(2)) else "없음"))
    patch_html(app_dir)
    bump_version(app_dir, args.version, args.code)
    patch_js(app_dir, args.version)
    patch_bridge(app_dir, args.version)
    print("완료")


if __name__ == "__main__":
    main()
