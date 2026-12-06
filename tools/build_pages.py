#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🌐 아이패드·웹(PWA) 판 만들기 — 앱 화면(www)을 GitHub Pages 폴더(docs/)로 복사

    python3 tools/build_pages.py            # docs/ 새로 만들기
    python3 tools/build_pages.py --check    # 개인정보·구글 비밀값이 없는지만 확인

GitHub Pages 가 https://ju78young.github.io/Diary/ 로 서비스하는 폴더가 docs/ 다.
앱 화면(app/src/main/assets/www)과 **같은 파일**을 그대로 쓰므로 폰·PC 와 화면이 하나다.

  · app.js · styles.css · sync.js · index.html · fonts/ · icons/ · manifest.webmanifest · sw.js
  · .nojekyll  — Jekyll 을 거치지 않고 파일을 그대로 올린다
  · docs/README.md — 이 폴더가 만들어진 것임을 알리는 짧은 안내

개인정보 보호: 공개 저장소이므로 개인용 값(클라이언트 보안 비밀 GOCSPX-…, 집 주소·좌표)이
들어 있으면 복사를 멈춘다. 데스크톱 앱 클라이언트 ID(BAKED)는 docs/ 에서 비운다.
웹용 '웹 애플리케이션' 클라이언트 ID 는 보안 비밀이 없는 공개 값이라 WEB_FALLBACK_ID 로
그대로 두어, 아이패드·홈 화면 앱에서 붙여넣기 없이 바로 승인할 수 있게 한다 (v1.5.3).
"""
import argparse
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DOCS = ROOT / "docs"

KEEP = [
    "index.html", "styles.css", "app.js", "sync.js", "manifest.webmanifest", "sw.js",
    "fonts", "icons",
]

# 공개 저장소에 남으면 안 되는 값 (v1.5.0)
#   · 구글 클라이언트 보안 비밀, 위도·경도 좌표 — 모양으로 찾는다
#   · 사는 곳·직장 지명 같은 개인 단어 — 이 파일에 적지 않고 tools/privacy_words.local.txt
#     (저장소에 올리지 않는 파일)에 한 줄씩 두고, 있으면 함께 검사한다.
#     검사 스크립트에 지명을 적으면 그 자체가 공개되기 때문.
FORBIDDEN = [
    (re.compile(r"GOCSPX-[A-Za-z0-9_\-]{5,}"), "구글 클라이언트 보안 비밀(GOCSPX-…)"),
    (re.compile(r"\b3[0-9]\.\d{3,},\s*12[0-9]\.\d{3,}\b"), "위도·경도 좌표"),
]
LOCAL_WORDS = ROOT / "tools" / "privacy_words.local.txt"


def forbidden_rules():
    rules = list(FORBIDDEN)
    if LOCAL_WORDS.exists():
        for line in LOCAL_WORDS.read_text(encoding="utf-8").splitlines():
            w = line.strip()
            if w and not w.startswith("#"):
                rules.append((re.compile(re.escape(w)), "개인 단어"))
    return rules

README = """# 누룽지 위클리 다이어리 — 아이패드·웹 판

이 폴더는 `tools/build_pages.py` 가 `app/src/main/assets/www/` 를 그대로 복사해 만든 것입니다.
손으로 고치지 말고 원본을 고친 뒤 다시 만들어 주세요.

    python3 tools/build_pages.py

GitHub Pages(https://ju78young.github.io/Diary/)가 이 폴더를 서비스합니다.
"""


def scan(paths):
    bad = []
    rules = forbidden_rules()
    for p in paths:
        if p.suffix.lower() not in (".html", ".js", ".css", ".json", ".webmanifest", ".md", ".txt"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        for rx, label in rules:
            m = rx.search(text)
            if m:
                bad.append((str(p.relative_to(ROOT)), label, m.group(0)[:24]))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="개인정보 검사만")
    args = ap.parse_args()

    src_files = [p for p in WWW.rglob("*") if p.is_file()]
    bad = scan(src_files)
    if bad:
        print("✗ 개인정보로 보이는 값이 원본에 있습니다 — 복사를 멈춥니다")
        for f, label, hit in bad:
            print("   · %s — %s (%s)" % (f, label, hit))
        return 1
    print("✓ 원본 검사 — 개인정보·구글 비밀값 0건 (%d개 파일)" % len(src_files))
    if args.check:
        return 0

    if DOCS.exists():
        shutil.rmtree(DOCS)
    DOCS.mkdir(parents=True)

    copied = 0
    for name in KEEP:
        s = WWW / name
        if not s.exists():
            print("  ! 없음: %s" % name)
            continue
        d = DOCS / name
        if s.is_dir():
            shutil.copytree(s, d)
            copied += sum(1 for _ in d.rglob("*") if _.is_file())
        else:
            shutil.copy2(s, d)
            copied += 1

    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    (DOCS / "README.md").write_text(README, encoding="utf-8")

    # 웹은 자기 클라이언트 ID 를 설정에서 받는다 — 안에 박힌 데스크톱 클라이언트(BAKED)는 비운다.
    # v1.5.3 — 웹 기본값(WEB_FALLBACK_ID)의 '웹 애플리케이션' 클라이언트 ID 는 보안 비밀이 없는
    #   공개 값이라 그대로 둔다(그래야 아이패드에서 바로 [연결 (구글 승인)] 을 누를 수 있다).
    sync_js = DOCS / "sync.js"
    text = sync_js.read_text(encoding="utf-8")
    text = re.sub(r"(let BAKED = \{ clientId: ')[0-9A-Za-z_\-]+\.apps\.googleusercontent\.com(')",
                  r"\1\2", text, count=1)
    if "const WEB_FALLBACK_ID = ''" in text:
        print("  ! 웹 기본 클라이언트 ID(WEB_FALLBACK_ID)가 비어 있습니다")
    sync_js.write_text(text, encoding="utf-8")

    total = sum(p.stat().st_size for p in DOCS.rglob("*") if p.is_file())
    print("✓ docs/ 만듦 — %d개 파일, %.1f MB" % (copied + 2, total / 1048576))
    for p in sorted(DOCS.rglob("*")):
        if p.is_file() and p.suffix in (".html", ".js", ".css", ".webmanifest"):
            print("   · %s (%.1f KB)" % (p.relative_to(DOCS), p.stat().st_size / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
