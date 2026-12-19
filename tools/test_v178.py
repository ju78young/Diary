#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🖼️ v1.7.8 점검 — 사진 저장 용량 최적화 옵션 (Playwright · 폰 390px)

    python3 tools/test_v178.py

확인하는 것
  A. 정적 — 버전 1.7.8 / versionCode 52 / sw 캐시 1.7.8 · docs 사본 일치 · 공개 파일 비밀값 없음
     · 설정의 사진 저장 화질·용량(용량 최적화 기본 / 원본 화질 그대로) · localStorage·prefs
     · v1.7.4~v1.7.7 수정(주간 월 이동·사진 자르기 createImageBitmap·엔터 시 사진 희미해짐/삭제) 보존
  B. 기본값 '용량 최적화' — 설정 화면 표시·문구·넘침 없음
  C. 원본 화질 그대로 전환 — localStorage 저장 · 새로고침 유지 · prefs 동기화(더 새것만) · 옛 기기 호환
  D. 4MB대(4000×3000, 약 4.6MB) 사진 실측 — 긴 변 1600px · JPEG 85% 로 줄어 1/10 이하 용량,
     작은 사진(800×600)은 키우지 않음, 월별 메모·주간 메모 사진에도 같은 규칙
  E. 원본 화질 그대로 모드 — 4000×3000 원본 바이트 그대로 보관
  F. 자르기 — v1.7.6 원본 비트맵 자르기 유지, 용량 최적화에서 1600px 초과분만 줄이고
     이미 1600px 이내인 사진은 다시 뭉개지지 않음
  G. 계좌 캡처 — OCR 은 원본(1440×3088)에서 먼저 읽고, 저장본은 긴 변 1200px · JPEG 82%
"""
import base64
import functools
import http.server
import json
import os
import pathlib
import re
import socket
import socketserver
import threading
import time

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DOCS = ROOT / "docs"
OUT = ROOT / "preview_run" / "v178"
OUT.mkdir(parents=True, exist_ok=True)

VER = "1.7.8"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()

FIXED_DATE = """(() => {
  const OFFSET = new Date('2026-12-20T07:10:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""


def make_samples():
    """점검용 샘플 — 실제 카메라 사진처럼 복잡한 4000×3000(약 4.6MB), 작은 800×600,
    계좌 캡처 1440×3088."""
    import numpy as np
    from PIL import Image, ImageDraw
    paths = {}
    # 1) 4MB대 사진 — 부드러운 색면 + 미세 입자 (촬영 사진과 비슷한 JPEG 크기)
    w, h = 4000, 3000
    rng = np.random.default_rng(7)
    small = rng.integers(0, 256, (94, 125, 3), dtype=np.uint8)
    base = np.array(Image.fromarray(small).resize((w, h), Image.BICUBIC), dtype=np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    grad = np.stack([(xx / w * 180 + 20), (yy / h * 160 + 40), ((xx + yy) / (w + h) * 200)], axis=2)
    grain = rng.normal(0, 4, (h, w, 1)).astype(np.float32)
    arr = np.clip(base * 0.65 + grad * 0.35 + grain, 0, 255).astype(np.uint8)
    big = OUT / "big_4000x3000.jpg"
    Image.fromarray(arr).save(big, "JPEG", quality=95)
    paths["big"] = big
    # 2) 작은 사진 800×600
    im = Image.new("RGB", (800, 600), (242, 244, 248))
    d = ImageDraw.Draw(im)
    for i in range(24):
        d.rectangle([20 + (i * 31) % 700, 20 + (i * 53) % 520, 90 + (i * 31) % 700, 70 + (i * 53) % 520],
                    fill=((i * 47) % 220, (i * 83) % 220, (i * 29) % 220))
    smallp = OUT / "small_800x600.jpg"
    im.save(smallp, "JPEG", quality=95)
    paths["small"] = smallp
    # 3) 계좌 캡처 1440×3088 (세로로 긴 폰 캡처)
    aw, ah = 1440, 3088
    cap = Image.new("RGB", (aw, ah), (255, 255, 255))
    c = ImageDraw.Draw(cap)
    c.rectangle([0, 0, aw, 210], fill=(24, 62, 110))
    c.rectangle([0, 210, aw, 360], fill=(238, 243, 250))
    for i in range(32):
        y = 420 + i * 78
        c.rectangle([70, y, 70 + 260 + (i * 37) % 420, y + 26], fill=(50 + i * 5 % 120, 60, 70))
        c.rectangle([aw - 470, y, aw - 80, y + 30], fill=(30, 70, 140))
        c.line([70, y + 48, aw - 70, y + 48], fill=(218, 222, 230), width=2)
    acct = OUT / "account_1440x3088.jpg"
    cap.save(acct, "JPEG", quality=95)
    paths["account"] = acct
    return paths


def static_checks(ok):
    print("\nA. 정적 점검")
    gradle = (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    app = (WWW / "app.js").read_text(encoding="utf-8")
    idx = (WWW / "index.html").read_text(encoding="utf-8")
    css = (WWW / "styles.css").read_text(encoding="utf-8")
    sw = (WWW / "sw.js").read_text(encoding="utf-8")
    sync = (WWW / "sync.js").read_text(encoding="utf-8")
    srv = (ROOT / "desktop" / "server.py").read_text(encoding="utf-8")
    bpc = (ROOT / "desktop" / "build_pc.py").read_text(encoding="utf-8")
    ok(('versionName = "%s"' % VER) in gradle and "versionCode = 52" in gradle,
       "gradle versionName %s · versionCode 52" % VER)
    ok("return v || '%s'" % VER in app, "app.js 기본 버전 %s" % VER)
    ok(("styles.css?v=%s" % VER) in idx and ("app.js?v=%s" % VER) in idx and ("sync.js?v=%s" % VER) in idx,
       "index.html 버전 쿼리 %s" % VER)
    ok(("nurungji-diary-%s" % VER) in sw, "sw.js 캐시 %s" % VER)
    ok(("const VERSION = '%s';" % VER) in sync, "sync.js VERSION %s" % VER)
    ok(('APP_VERSION = "%s"' % VER) in srv, "server.py APP_VERSION %s" % VER)
    ok(('VERSION = "%s"' % VER) in bpc, "build_pc.py VERSION %s" % VER)
    for f in ("app.js", "index.html", "styles.css", "sw.js"):
        ok((WWW / f).read_bytes() == (DOCS / f).read_bytes(), "docs/%s 가 앱 화면과 같다" % f)
    ok(("const VERSION = '%s';" % VER) in (DOCS / "sync.js").read_text(encoding="utf-8"),
       "docs/sync.js VERSION %s" % VER)
    # 공개 저장소에 비밀값 없음
    secret_hit = False
    for p in list(WWW.glob("*")) + [ROOT / "README.md"]:
        if p.is_file() and p.suffix in (".js", ".html", ".css", ".md", ".json"):
            t = p.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"GOCSPX-[A-Za-z0-9_\-]{5,}", t) or re.search(r"\b3[0-9]\.\d{3,},\s*12[0-9]\.\d{3,}\b", t):
                secret_hit = True
    ok(not secret_hit, "공개 파일에 OAuth 보안 비밀·위치 좌표 없음")

    # 설정 UI · 기본값 · 저장
    ok('id="photoSaveSeg"' in idx and 'data-photo-mode="optimized"' in idx and 'data-photo-mode="original"' in idx,
       "설정에 사진 저장 화질·용량 두 가지 선택")
    ok("용량 최적화" in idx and "원본 화질 그대로" in idx and "권장" in idx,
       "선택 이름 — 용량 최적화(권장) / 원본 화질 그대로")
    ok("photoSaveMode: 'optimized'" in app, "기본값은 용량 최적화")
    for fn in ("normalizePhotoSaveMode", "photoSaveMode", "photoSaveSpec", "setPhotoSaveMode", "paintPhotoSaveMode"):
        ok(("function %s" % fn) in app, "app.js %s" % fn)
    ok("maxSide: 1600, quality: 0.85" in app and "maxSide: 1200, quality: 0.82" in app,
       "용량 최적화 규격 — 일반 1600/85% · 계좌 1200/82%")
    ok("photoSaveMode: photoSaveMode()" in app and "hasPhoto = prefs.photoSaveMode" in app,
       "prefs 동기화에 photoSaveMode 포함 · 옛 prefs 호환")
    ok("drawTo(full, img, opt.maxSide)" in app and "canvasBlob(full, opt.quality)" in app,
       "사진 추가 — 비율 유지 리사이즈 + JPEG 품질 적용")
    ok("ocrOriginalFile(file)" in app and "const res = await ocrOriginalFile(f)" in app
       and "readAmountsFromCaptures(metas, day, preOcr)" in app,
       "계좌 캡처 — 저장 전에 원본 파일에서 OCR")
    ok("photoSaveMode: () => photoSaveMode()" in app and "setPhotoSaveMode: m =>" in app,
       "NurungjiDiary 에 photoSaveMode 공개")

    # v1.7.4~v1.7.7 회귀 방지 표식
    ok("function weekLabelParts" in app and "function diaryGoNext" in app and "function diaryGoPrev" in app
       and "7일씩" in app, "v1.7.4 주차 계산·연말연초 7일 이동 보존")
    ok("selectDiaryMemoPhoto(item.id, item.photoId)" in app and "photo-save-seg" in css,
       "v1.7.5 사진 선택·끌기 터치 개선 보존")
    ok("createImageBitmap(src.blob)" in app and "rec.screen.size > (rec.thumb ? rec.thumb.size * 2 : 0)" in app,
       "v1.7.6 자르기 원본 비트맵·화면 사본 검증 보존")
    ok("function fitWeekMemoInput" in app and "wm-has-text" in css and "function deleteSelectedPhoto" in app
       and "wpbDelete" in idx and "ctx2.date && (!state.dayData || state.dayData.date !== ctx2.date)" in app,
       "v1.7.7 엔터 시 희미해짐 수정·삭제 버튼 보존")


def wait_until(page, expr, arg=None, timeout=25.0):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = page.evaluate(expr, arg) if arg is not None else page.evaluate(expr)
        if last:
            return last
        page.wait_for_timeout(400)
    return last


def main():
    from playwright.sync_api import sync_playwright

    paths = make_samples()
    big_size = paths["big"].stat().st_size
    small_size = paths["small"].stat().st_size
    acct_size = paths["account"].stat().st_size
    print("샘플: big=%.2fMB · small=%.1fKB · account=%.1fKB" % (
        big_size / 1048576, small_size / 1024, acct_size / 1024))

    passed = 0
    failed = []

    def ok(cond, name, detail=""):
        nonlocal passed
        if cond:
            passed += 1
            print(f"  ✓ {name}")
        else:
            failed.append(name)
            print(f"  ✗ {name} — {detail}")

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(
        ("127.0.0.1", PORT), functools.partial(H, directory=str(WWW)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    try:
        static_checks(ok)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                      is_mobile=True, has_touch=True, device_scale_factor=2,
                                      locale="ko-KR", timezone_id="Asia/Seoul")
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(FIXED_DATE)
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(700)

            print("\nB. 기본값 — 용량 최적화 · 설정 화면")
            ok(page.evaluate("() => window.NurungjiTest.photoSaveMode()") == "optimized",
               "처음 실행 기본값이 용량 최적화")
            page.click("#settingsBtn")
            page.wait_for_timeout(400)
            ui = page.evaluate("""() => {
              const seg = document.querySelector('#photoSaveSeg');
              const btns = [...seg.querySelectorAll('.seg-btn')];
              return {
                visible: !document.querySelector('#settingsModal').classList.contains('hidden'),
                labels: btns.map(b => b.textContent.trim()),
                active: btns.filter(b => b.classList.contains('on')).map(b => b.dataset.photoMode),
                note: (document.querySelector('#photoSaveNote') || {}).textContent || '',
                fits: btns.every(b => b.scrollWidth <= b.clientWidth + 1),
                overflow: seg.scrollWidth <= seg.clientWidth + 1,
                hint: (document.querySelector('#dayPhotoHint') || {}).textContent || '',
              };
            }""")
            ok(ui["visible"] and ui["active"] == ["optimized"], "설정 화면에서 용량 최적화가 기본 선택", json.dumps(ui, ensure_ascii=False))
            ok(all("용량 최적화" in x for x in ui["labels"][:1]) and "원본 화질 그대로" in ui["labels"][1],
               "두 선택 이름이 표시됨", json.dumps(ui["labels"], ensure_ascii=False))
            ok("1600px" in ui["note"] and "85%" in ui["note"] and "1200px" in ui["note"] and "82%" in ui["note"]
               and "원본에서 먼저" in ui["note"], "용량 최적화 설명에 규격·원본 OCR 문구", ui["note"])
            ok(ui["fits"] and ui["overflow"], "390px 폰에서 두 버튼 글자 잘림·가로 넘침 없음", json.dumps(ui, ensure_ascii=False))
            ok("1600px" in ui["hint"] and "85%" in ui["hint"], "일간 사진 안내도 최적화 규격으로 바뀜", ui["hint"])
            page.evaluate("() => document.querySelector('#photoSaveSect').scrollIntoView({block:'center'})")
            page.wait_for_timeout(250)
            page.screenshot(path=str(OUT / "settings_optimized.png"))

            print("\nC. 원본 화질 그대로 전환 — 저장 · 새로고침 · prefs")
            page.click('#photoSaveSeg .seg-btn[data-photo-mode="original"]')
            page.wait_for_timeout(350)
            st = page.evaluate("() => ({ mode: NurungjiTest.photoSaveMode(), ls: JSON.parse(localStorage.getItem('nurungji.settings.v1') || '{}'), prefs: NurungjiTest.prefs(), note: document.querySelector('#photoSaveNote').textContent, hint: document.querySelector('#dayPhotoHint').textContent })")
            ok(st["mode"] == "original" and st["ls"].get("photoSaveMode") == "original",
               "원본 화질 그대로 — API·localStorage 저장", json.dumps(st["ls"], ensure_ascii=False))
            ok(st["ls"].get("dayFieldsAt", 0) > 0 and st["prefs"].get("photoSaveMode") == "original"
               and st["prefs"].get("updatedAt", 0) > 0, "prefs 에 photoSaveMode·updatedAt 포함")
            ok("원본 화질 그대로" in st["note"] and "원본" in st["hint"], "설정·일간 안내가 원본 모드로 바뀜")
            ok("원본" in st["hint"], "일간 사진 안내 원본 문구", st["hint"])
            page.screenshot(path=str(OUT / "settings_original.png"))
            page.click('#settingsModal [data-close="settingsModal"]')
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(600)
            ok(page.evaluate("() => NurungjiTest.photoSaveMode()") == "original",
               "새로고침(앱 다시 열기) 뒤에도 원본 모드 유지")
            page.click("#settingsBtn")
            page.wait_for_timeout(350)
            active = page.evaluate("() => [...document.querySelectorAll('#photoSaveSeg .seg-btn.on')].map(b => b.dataset.photoMode)")
            ok(active == ["original"], "다시 연 설정에서 원본 화질 그대로 선택 표시", str(active))
            page.click('#photoSaveSeg .seg-btn[data-photo-mode="optimized"]')
            page.wait_for_timeout(300)
            ok(page.evaluate("() => JSON.parse(localStorage.getItem('nurungji.settings.v1')).photoSaveMode") == "optimized",
               "용량 최적화로 되돌리면 localStorage 에도 optimized")
            page.click('#settingsModal [data-close="settingsModal"]')
            page.wait_for_timeout(250)

            # prefs 로 다른 기기 설정 받기
            ap = page.evaluate("""() => {
              const api = window.NurungjiDiary;
              const ts = Date.now() + 6000;
              const okOld = api.applyPrefs({ photoSaveMode: 'original', updatedAt: 1 });
              const m0 = api.photoSaveMode();
              const okNew = api.applyPrefs({ photoSaveMode: 'original', updatedAt: ts });
              const m1 = api.photoSaveMode();
              // 옛 기기(prefs 에 photoSaveMode 없음)의 더 새 설정은 사진 설정을 건드리지 않는다
              const okLegacy = api.applyPrefs({ dayOrder: api.dayOrder ? null : null, updatedAt: ts + 5000 });
              const m2 = api.photoSaveMode();
              api.setPhotoSaveMode('optimized');
              return { okOld, m0, okNew, m1, okLegacy, m2, back: api.photoSaveMode() };
            }""")
            ok(ap["okOld"] is False and ap["m0"] == "optimized", "옛 updatedAt prefs 는 무시", str(ap))
            ok(ap["okNew"] is True and ap["m1"] == "original", "더 새 prefs(photoSaveMode) 를 받으면 원본 모드로 바뀜", str(ap))
            ok(ap["m2"] == "original" and ap["back"] == "optimized",
               "옛 기기(prefs 에 photoSaveMode 없음)는 현재 사진 설정을 유지", str(ap))

            print("\nD. 용량 최적화 — 4MB대 사진 실측 · 작은 사진 · 월별/주간 메모")
            page.evaluate("async () => { await NurungjiTest.goDay('2026-12-18'); }")
            page.wait_for_timeout(700)
            page.set_input_files("#photoInput", str(paths["big"]))
            ids = wait_until(page, "async () => { const l = await NurungjiTest.dayPhotoLists('2026-12-18'); return l.day.length ? l.day : null; }", timeout=30)
            ok(bool(ids), "일간 사진 업로드 완료", str(ids))
            big_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", ids[0]) if ids else None
            ok(big_meta and (big_meta["w"], big_meta["h"]) == (1600, 1200) and "jpeg" in big_meta["type"],
               "4000×3000 → 1600×1200 JPEG 로 비율 유지 축소", str(big_meta))
            ok(big_meta and big_meta["size"] <= big_size * 0.15 and big_meta["size"] < 600 * 1024,
               "4.61MB → %dKB (%.1f%% · 1/%.1f 절감)" % (
                   (big_meta["size"] / 1024) if big_meta else 0,
                   (big_meta["size"] / big_size * 100) if big_meta else 0,
                   (big_size / big_meta["size"]) if big_meta and big_meta["size"] else 0),
               str(big_meta))
            print("    · 실측: %.2f MB → %d KB (%.1f%% · 1/%.1f)" % (
                big_size / 1048576, big_meta["size"] / 1024 if big_meta else 0,
                big_meta["size"] / big_size * 100 if big_meta else 0,
                big_size / big_meta["size"] if big_meta and big_meta["size"] else 0))

            page.set_input_files("#photoInput", str(paths["small"]))
            ids2 = wait_until(page, "async () => { const l = await NurungjiTest.dayPhotoLists('2026-12-18'); return l.day.length >= 2 ? l.day : null; }", timeout=20)
            small_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", ids2[1]) if ids2 else None
            ok(small_meta and (small_meta["w"], small_meta["h"]) == (800, 600),
               "800×600 사진은 키우지 않고 800×600 그대로", str(small_meta))
            ok(small_meta and small_meta["size"] <= small_size,
               "작은 사진 최적화 저장본이 원본보다 크지 않음 (%d ≤ %d B)" % (
                   small_meta["size"] if small_meta else 0, small_size), str(small_meta))

            # 월별 메모 사진 — 탭에서 파일 고르기
            page.evaluate("() => document.querySelector('.tab[data-view=\"memo\"]').click()")
            page.wait_for_timeout(800)
            page.set_input_files("#memoPhotoInput", str(paths["big"]))
            mem = wait_until(page, """() => { const d = NurungjiTest.memoDebug(); const it = d.rec && d.rec.items.find(i => i.type === 'photo'); return it ? { id: it.photoId, month: d.month } : null; }""", timeout=30)
            ok(bool(mem), "월별 메모 사진 추가", str(mem))
            mm_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", mem["id"]) if mem else None
            ok(mm_meta and (mm_meta["w"], mm_meta["h"]) == (1600, 1200) and mm_meta["size"] < 600 * 1024,
               "월별 메모 사진도 1600×1200 · %dKB" % ((mm_meta["size"] / 1024) if mm_meta else 0), str(mm_meta))

            # 주간 MEMO 칸 사진 — 2400×1800 캔버스 사진으로 확인
            page.evaluate("async () => { await NurungjiTest.goWeekOf('2026-12-16'); }")
            page.wait_for_timeout(900)
            week = page.evaluate("() => { const el = document.querySelector('.wd-wm'); return el ? el.dataset.week : null; }")
            wm_n = page.evaluate("""async (week) => {
              const c = document.createElement('canvas'); c.width = 2400; c.height = 1800;
              const g = c.getContext('2d');
              const gr = g.createLinearGradient(0, 0, 2400, 1800);
              gr.addColorStop(0, '#bcd7f0'); gr.addColorStop(.5, '#f2d2b0'); gr.addColorStop(1, '#8ec5a4');
              g.fillStyle = gr; g.fillRect(0, 0, 2400, 1800);
              g.fillStyle = 'rgba(30,40,70,.55)';
              for (let i = 0; i < 80; i++) g.fillRect((i * 137) % 2300, (i * 211) % 1700, 90, 34);
              const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', .95));
              return await NurungjiTest.weekMemoAdd(week, [new File([blob], 'week.jpg', { type: 'image/jpeg' })]);
            }""", week)
            wm_dbg = page.evaluate("(date) => NurungjiTest.weekMemoDebug(date)", week)
            last_pid = wm_dbg["photos"][-1]["id"] if wm_dbg.get("photos") else None
            wm_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", last_pid) if last_pid else None
            ok(wm_n >= 1 and wm_meta and (wm_meta["w"], wm_meta["h"]) == (1600, 1200) and wm_meta["size"] < 500 * 1024,
               "주간 메모 사진도 2400×1800 → 1600×1200 · %dKB" % ((wm_meta["size"] / 1024) if wm_meta else 0), str(wm_meta))

            print("\nE. 원본 화질 그대로 모드 — 원본 바이트 그대로")
            page.evaluate("() => NurungjiTest.setPhotoSaveMode('original')")
            page.evaluate("async () => { await NurungjiTest.goDay('2026-12-19'); }")
            page.wait_for_timeout(650)
            page.set_input_files("#photoInput", str(paths["big"]))
            ids3 = wait_until(page, "async () => { const l = await NurungjiTest.dayPhotoLists('2026-12-19'); return l.day.length ? l.day : null; }", timeout=30)
            orig_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", ids3[0]) if ids3 else None
            ok(bool(orig_meta) and (orig_meta["w"], orig_meta["h"]) == (4000, 3000),
               "원본 모드 — 4000×3000 해상도 그대로", str(orig_meta))
            ok(bool(orig_meta) and orig_meta["size"] == big_size,
               "원본 모드 — 고른 파일 바이트 그대로 (%d B)" % big_size, str(orig_meta))
            page.evaluate("() => NurungjiTest.setPhotoSaveMode('optimized')")

            print("\nF. 자르기 — v1.7.6 원본 비트맵 유지 · 최적화 상한")
            # 원본 모드로 넣어 둔 4000×3000 사진을 용량 최적화 상태에서 자르면 1600×1200 이하로
            pid_big = ids3[0]
            page.evaluate("async (id) => { await NurungjiTest.openCropModal(id); }", pid_big)
            page.wait_for_timeout(500)
            page.click("#cropApply")
            cropped = wait_until(page, "async (id) => { const m = await NurungjiTest.photoMeta(id); return m && m.w !== 4000 ? m : null; }", pid_big, timeout=20)
            ok(bool(cropped) and (cropped["w"], cropped["h"]) == (1600, 1200),
               "용량 최적화에서 자른 결과가 1600×1200 로 줄어듦", str(cropped))
            ok(bool(cropped) and cropped["size"] < big_size * 0.15,
               "자른 저장본 용량도 %dKB 로 가벼움" % ((cropped["size"] / 1024) if cropped else 0))
            # 이미 1600×1200 인 사진을 자르면 다시 줄이지 않고 선명하게 유지 (v1.7.6/1.7.7)
            pid_opt = ids[0]
            page.evaluate("async () => { await NurungjiTest.goDay('2026-12-18'); }")
            page.wait_for_timeout(500)
            page.evaluate("async (id) => { await NurungjiTest.openCropModal(id); }", pid_opt)
            page.wait_for_timeout(500)
            page.click("#cropApply")
            crop2 = wait_until(page, "async (id) => { const m = await NurungjiTest.photoMeta(id); return m && m.w === 1600 && m.h === 1200 && m.size !== %d ? m : null; }" % (big_meta["size"] if big_meta else 0), pid_opt, timeout=20)
            ok(bool(crop2) and (crop2["w"], crop2["h"]) == (1600, 1200) and crop2["size"] > 150 * 1024,
               "1600px 사진 자르기 — 해상도·화질 유지 (%dKB)" % ((crop2["size"] / 1024) if crop2 else 0), str(crop2))
            # 자른 사진이 비어 있지 않고 대비가 살아 있는지 픽셀로 확인
            stat = page.evaluate("""async (id) => {
              const rec = await NurungjiTest.getPhoto(id);
              const bm = await createImageBitmap(rec.blob);
              const c = document.createElement('canvas'); c.width = 80; c.height = 60;
              const g = c.getContext('2d'); g.drawImage(bm, 0, 0, 80, 60);
              bm.close && bm.close();
              const d = g.getImageData(0, 0, 80, 60).data;
              let sum = 0, sum2 = 0, n = d.length / 4;
              for (let i = 0; i < d.length; i += 4) { const y = (d[i] * .299 + d[i+1] * .587 + d[i+2] * .114); sum += y; sum2 += y * y; }
              const mean = sum / n; return { mean: Math.round(mean), std: Math.round(Math.sqrt(Math.max(0, sum2 / n - mean * mean))) };
            }""", pid_opt)
            ok(stat and stat["std"] > 12, "자른 사진이 희미하거나 비지 않음 (명암 표준편차 %s)" % (stat.get("std") if stat else "?"), str(stat))

            print("\nG. 계좌 캡처 — 원본에서 OCR 먼저 · 저장본은 1200px · 82%")
            page.evaluate("async () => { await NurungjiTest.goDay('2026-12-18'); }")
            page.wait_for_timeout(500)
            page.evaluate("""() => {
              window.__ocrCalls = [];
              window.NurungjiTest.setOcrReader(async (blob) => {
                let dims = null;
                try { const bm = await createImageBitmap(blob); dims = [bm.width, bm.height]; bm.close && bm.close(); } catch (e) { /* 무시 */ }
                window.__ocrCalls.push({ size: blob.size, type: blob.type, dims });
                return { ok: true, total: { value: 12345678, label: '총 평가금액' } };
              });
            }""")
            page.set_input_files("#accPhotoInput", str(paths["account"]))
            acc_wait = wait_until(page, """async () => {
              const l = await NurungjiTest.dayPhotoLists('2026-12-18');
              const d = await NurungjiTest.getDay('2026-12-18');
              return (l.account.length >= 1 && (d.account.amount || '').includes('12,345,678')) ? { id: l.account[0], amount: d.account.amount } : null;
            }""", timeout=25)
            ok(bool(acc_wait) and acc_wait["amount"].startswith("12,345,678"),
               "계좌 캡처 — OCR 결과로 총액 칸이 채워짐", str(acc_wait))
            calls = page.evaluate("() => window.__ocrCalls")
            ok(bool(calls) and calls[0]["size"] == acct_size and calls[0]["dims"] == [1440, 3088],
               "OCR 은 저장본이 아니라 원본(1440×3088 · %dKB)을 읽음" % (acct_size / 1024), str(calls))
            acc_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", acc_wait["id"]) if acc_wait else None
            ok(acc_meta and (acc_meta["w"], acc_meta["h"]) == (560, 1200) and "jpeg" in acc_meta["type"],
               "계좌 캡처 저장본은 긴 변 1200px (560×1200 JPEG, 비율 유지)", str(acc_meta))
            ok(acc_meta and acc_meta["size"] < acct_size * 0.7,
               "계좌 캡처 저장본 용량 절감 (%dKB → %dKB)" % (acct_size / 1024, (acc_meta["size"] / 1024) if acc_meta else 0), str(acc_meta))
            ok(bool(acc_wait) and page.evaluate("(id) => NurungjiTest.photoExists(id)", acc_wait["id"]) is True, "계좌 캡처 사진이 저장소에 있음")

            # 퇴직연금 전용 📷 흐름도 원본 OCR → 저장본 1200px
            page.evaluate("""() => { const inp = document.querySelector('#accAimInput'); inp.dataset.aim = 'pension'; }""")
            page.set_input_files("#accAimInput", str(paths["account"]))
            aim_wait = wait_until(page, """async () => {
              const l = await NurungjiTest.dayPhotoLists('2026-12-18');
              const d = await NurungjiTest.getDay('2026-12-18');
              return (l.account.length >= 2 && (d.account.pension || '').includes('12,345,678')) ? { id: l.account[1], pension: d.account.pension } : null;
            }""", timeout=25)
            calls2 = page.evaluate("() => window.__ocrCalls")
            aim_meta = page.evaluate("(id) => NurungjiTest.photoMeta(id)", aim_wait["id"]) if aim_wait else None
            ok(bool(aim_wait), "퇴직연금 📷 캡처 — OCR 금액이 퇴직연금 칸에 들어감", str(aim_wait))
            ok(len(calls2) >= 2 and calls2[1]["dims"] == [1440, 3088] and calls2[1]["size"] == acct_size,
               "퇴직연금 캡처도 OCR 은 원본(1440×3088)에서", str(calls2))
            ok(aim_meta and (aim_meta["w"], aim_meta["h"]) == (560, 1200), "퇴직연금 캡처 저장본도 긴 변 1200px (560×1200)", str(aim_meta))

            # 원본 모드에서는 계좌 캡처도 원본 그대로
            page.evaluate("() => NurungjiTest.setPhotoSaveMode('original')")
            page.evaluate("async () => { await NurungjiTest.goDay('2026-12-17'); }")
            page.wait_for_timeout(500)
            page.set_input_files("#accPhotoInput", str(paths["account"]))
            a2 = wait_until(page, "async () => { const l = await NurungjiTest.dayPhotoLists('2026-12-17'); return l.account.length ? l.account[0] : null; }", timeout=25)
            a2m = page.evaluate("(id) => NurungjiTest.photoMeta(id)", a2) if a2 else None
            ok(a2m and (a2m["w"], a2m["h"]) == (1440, 3088) and a2m["size"] == acct_size,
               "원본 모드 계좌 캡처 — 1440×3088 원본 그대로", str(a2m))
            page.evaluate("() => { NurungjiTest.setOcrReader(null); NurungjiTest.setPhotoSaveMode('optimized'); }")

            print("\nH. 마무리")
            ok(not errors, "페이지 JS 오류 0개", "; ".join(errors[:3]))
            page.screenshot(path=str(OUT / "final_phone.png"))
            browser.close()
    finally:
        httpd.shutdown()

    print(f"\n결과: {passed}/{passed + len(failed)} 통과")
    if failed:
        for f in failed:
            print("  실패:", f)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
