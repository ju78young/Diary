#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.5.4 점검 — 연말·연초 엣지케이스 4종 (Playwright)

    python3 tools/test_v154_edge_cases.py

확인하는 것
  A. 주간 MEMO 사진과 글자 레이어 (1번)
     · 일반 모드(사진 배치 OFF)에서 사진이 글자 위를 덮어도 글 입력칸이 위(z-index 2)에 있고,
       사진은 pointer-events:none 이라 사진 위를 눌러도 그 자리에서 글을 고친다
     · 크게 보기는 사진 우상단의 작은 🔍 로만 연다 — 사진 몸통을 눌러도 라이트박스가 열리지 않는다
     · 사진 배치 ON 이면 🔍 는 숨고 사진을 직접 골라 끌 수 있다
     · PDF 도 글자가 사진 위(z-index 2)에 찍히고, 글자 뒤에 종이색을 깔아 읽힌다
  B. 연말·연초 경계 주간 weekMemo (2번)
     · 12월 마지막 주(일 12.27 ~ 토 1.02) 메모가 1월 첫 주 화면  그대로 보인다
     · 조회 범위(days)에 일요일 키가 없어도 날짜 키로 찾아 그린다 (weekMemoCellProbe)
     · 1년 PDF 2026 의 52번째 주에 메모·사진이 찍히고, 다음 해 1월 1~2일 기록도 빈 칸이 아니다
     · 내용 검색이 주간 메모 글을 찾고, 연도가 걸친 주(일요일 2025-12-28 → 목 2026-01-01)는
       두 해 어느 쪽에서 찾아도 나온다 · 결과를 누르면 그 주 종이로 간다
     · 백업(buildBackup)에 그 주 일요일 키의 weekMemo 좌표·사진이 실리고, 복원해도 남는다
  C. PWA 서비스 워커 업데이트 (4번)
     · sw.js 에 skipWaiting · clients.claim · 'SKIP_WAITING' 메시지 · 새 캐시 이름
     · 새 워커가 기다리지 않고 바로 활성화되어 이 페이지를 넘겨받는다 (postMessage 로 확인)
     · 새 버전이 준비되면 '새 버전이 준비되었습니다 · 새로고침' 배너가 뜨고, 누르면 새로고침된다
"""
import functools
import http.server
import json
import os
import pathlib
import re
import socketserver
import sys
import threading
import time

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run" / "v154"
PORT = 8970

sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402
from test_v153_memo_sketchbook import WM_SEED  # noqa: E402

WEEK_SUN = "2026-11-29"
WM_KEY = "week:" + WEEK_SUN


# ---------------------------------------------------------------- 연말·연초 씨앗
BOUNDARY_SEED = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const c = document.createElement('canvas'); c.width = 640; c.height = 480;
  const g = c.getContext('2d'); g.fillStyle = '#2E4A6B'; g.fillRect(0, 0, 640, 480);
  g.fillStyle = '#FFF'; g.font = '44px sans-serif'; g.fillText('연말 사진', 40, 90);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', moods: [],
    memo: '', schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false }, shopping: [],
    account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const rows = [
    mk('2026-12-27', { memo: '12월 마지막 주 일요일', weekMemo: {
      note: '연말 마무리 · 12월 마지막 주 메모', photos: [
        { id: 'b-1', w: 640, h: 480, ts: Date.now(), layout: { x: 6, y: 30, w: 40, h: 30, u: 'w' } },
        { id: 'b-2', w: 640, h: 480, ts: Date.now(), layout: { x: 50, y: 10, w: 35, h: 26, u: 'w' } } ] } }),
    mk('2026-12-31', { memo: '한 해 마지막 날' }),
    mk('2027-01-01', { memo: '신정 연휴 시작',
      schedules: [{ id: 's1', time: '10:00', title: '새해 아침 산책', done: false }] }),
    mk('2027-01-02', { memo: '1월 첫 토요일' }),
    mk('2025-12-28', { memo: '2025 마지막 주일', weekMemo: {
      note: '연말연초 경계 메모', photos: [{ id: 'b-3', w: 640, h: 480, ts: Date.now() }] } })
  ];
  await new Promise(r => { const t = db.transaction(['days', 'photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    rows.forEach(d => ((d.weekMemo && d.weekMemo.photos) || []).forEach(p =>
      t.objectStore('photos').put({ id: p.id, day: d.date, cat: 'week', blob, thumb: blob,
                                    w: p.w, h: p.h, ts: Date.now() })));
    t.oncomplete = r; });
  db.close(); return true;
}"""

# MEMO 사진 하나를 글자 위(칸 위쪽)로 크게 덮이게 놓는다
COVER_TEXT = r"""async () => {
  await NurungjiTest.setPhotoLayout('week:2026-11-29', 'wm-0', { x: 2, y: 2, w: 56 });
  await NurungjiTest.setPhotoLayout('week:2026-11-29', 'wm-1', { x: 60, y: 2, w: 38 });
  return true;
}"""

MEASURE_LAYERS = r"""() => {
  const c = document.querySelector('#wdPage .wd-wm');
  if (!c) return { found: false };
  const ta = c.querySelector('.wd-wm-input');
  const layer = c.querySelector('.wd-phlayer');
  const zoomLayer = c.querySelector('.wd-wm-zooms');
  const badges = Array.from(c.querySelectorAll('.wd-wm-zoom'));
  const cs = el => el ? getComputedStyle(el) : null;
  const box = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x: +b.x.toFixed(2), y: +b.y.toFixed(2), w: +b.width.toFixed(2), h: +b.height.toFixed(2) }; };
  const photos = Array.from(c.querySelectorAll('.wd-ph')).map(el => ({
    pid: el.dataset.pid, box: box(el), pe: cs(el).pointerEvents }));
  return {
    found: true, taZ: cs(ta).zIndex, layerZ: cs(layer).zIndex, zoomZ: zoomLayer ? cs(zoomLayer).zIndex : '',
    taBg: cs(ta).backgroundColor, taShadow: cs(ta).textShadow,
    taBox: box(ta), photoPE: photos.map(p => p.pe), photos,
    badgeCount: badges.length,
    badges: badges.map(b => ({ pid: b.dataset.pid, box: box(b), display: cs(b).display,
                               pe: cs(b).pointerEvents })),
    focus: document.activeElement ? document.activeElement.className : '',
    lbOpen: !document.querySelector('#lightbox').classList.contains('hidden'),
    lbCat: NurungjiTest.lightboxDebug().cat,
    bodyClass: c.querySelector('.wd-wm-body').className
  };
}"""

PDF_LAYERS = r"""() => {
  const cell = document.querySelector('#yearPrint .yw-wm');
  if (!cell) return { found: false };
  const note = cell.querySelector('.yw-wm-note');
  const layer = cell.querySelector('.yw-phlayer');
  const cs = el => el ? getComputedStyle(el) : null;
  return {
    found: true,
    noteZ: cs(note).zIndex, layerZ: cs(layer).zIndex,
    noteBg: cs(note).backgroundColor, note: (note || {}).textContent || '',
    photos: cell.querySelectorAll('.yw-ph').length
  };
}"""

WEEK_STATE = r"""() => {
  const c = document.querySelector('#wdPage .wd-wm');
  return {
    week: c ? c.dataset.week : '',
    note: c ? (c.querySelector('.wd-wm-input') || {}).value || '' : '',
    photos: c ? c.querySelectorAll('.wd-ph').length : 0,
    zooms: c ? c.querySelectorAll('.wd-wm-zoom').length : 0,
    view: NurungjiTest.weekDebug().view, page: NurungjiTest.weekDebug().page
  };
}"""

YEAR_PAGE = r"""() => {
  const pages = Array.from(document.querySelectorAll('#yearPrint .year-page'));
  const p52 = pages.find(p => {
    const r = p.querySelector('.yw-range');
    return r && r.textContent.indexOf('12.27') >= 0 && r.textContent.indexOf('1.02') >= 0;
  });
  if (!p52) return { pages: pages.length, found: false };
  const jan = p52.querySelector('.yw-day[data-date="2027-01-01"]');
  const memoCell = p52.querySelector('.yw-wm');
  return {
    pages: pages.length, found: true,
    range: p52.querySelector('.yw-range').textContent.replace(/\s+/g, ' ').trim(),
    note: (p52.querySelector('.yw-wm-note') || {}).textContent || '',
    photos: memoCell ? memoCell.querySelectorAll('.yw-ph').length : 0,
    janText: jan ? jan.textContent.replace(/\s+/g, ' ').trim() : '',
    janPhotos: jan ? jan.querySelectorAll('.yw-ph').length : 0
  };
}"""

# 서비스 워커 — 새 워커가 활성화되면 이 페이지로 알린다 (skipWaiting + claim 확인용)
SW_V2_EXTRA = """
const CACHE_V2 = 'nurungji-diary-1.5.4-probe';
self.addEventListener('install', e => { e.waitUntil(self.skipWaiting()); });
self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ includeUncontrolled: true });
    cs.forEach(c => c.postMessage('SW_V2_ACTIVE'));
    await self.clients.claim();
  })());
});
"""


class SwHandler(http.server.SimpleHTTPRequestHandler):
    """sw.js 만 바꿔 끼울 수 있는 작은 서버 (새 버전 배포를 흉내 낸다)."""

    sw_text = None

    def do_GET(self):
        if self.path.split("?")[0] == "/sw.js" and SwHandler.sw_text:
            body = SwHandler.sw_text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(SwHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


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


def wait_for(page, fn, timeout=12.0, gap=250):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        page.wait_for_timeout(gap)
    return fn()


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(parents=True, exist_ok=True)
    c = Checker()
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            base = "http://127.0.0.1:%d/" % PORT

            def load(w=768, h=1024):
                ctx = browser.new_context(viewport={"width": w, "height": h},
                                          device_scale_factor=2 if w < 900 else 1)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.add_init_script(FIXED_DATE)
                pg.goto(base + "index.html", wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                pg.evaluate(SEED)
                pg.wait_for_timeout(150)
                pg.evaluate(WM_SEED, 2)
                pg.wait_for_timeout(200)
                pg.evaluate(COVER_TEXT)
                pg.wait_for_timeout(400)
                return ctx, pg, errs

            # ============================================================
            print("\nA. 주간 MEMO — 사진이 글자를 가로채지 않는다 (1번)")
            ctx, page, errs = load()
            m = page.evaluate(MEASURE_LAYERS)
            c.ok(m["found"], "주간 장에 MEMO 칸이 있다")
            c.ok(int(m["taZ"]) > int(m["layerZ"]),
                 "글 입력칸(z-index)이 사진 레이어보다 위 — 글자가 사진 위에 보인다",
                 "ta %s · layer %s" % (m["taZ"], m["layerZ"]))
            c.ok(int(m["zoomZ"]) > int(m["taZ"]),
                 "🔍 레이어는 글 입력칸보다 위 — 사진 위에 있어도 눌린다",
                 "zoom %s · ta %s" % (m["zoomZ"], m["taZ"]))
            c.ok(all(pe == "none" for pe in m["photoPE"]),
                 "일반 모드에서 사진은 포인터를 받지 않는다(글 수정 우선)", str(m["photoPE"]))
            c.ok("rgba" in m["taBg"] and m["taBg"].replace(" ", "").endswith(",0.62)"),
                 "글자 뒤에 종이색을 살짝 깔아 사진 위에서도 읽힌다", m["taBg"])
            c.ok(m["taShadow"] and m["taShadow"] != "none", "글자에 종이색 테두리(가독성)", m["taShadow"][:40])
            c.ok(m["badgeCount"] == 2 and all(b["display"] != "none" for b in m["badges"]),
                 "사진마다 🔍 단추가 보인다", json.dumps([b["display"] for b in m["badges"]]))
            at_right = []
            for ph in m["photos"]:
                bd = next((b for b in m["badges"] if b["pid"] == ph["pid"]), None)
                if not bd:
                    continue
                at_right.append(abs((bd["box"]["x"] + bd["box"]["w"]) - (ph["box"]["x"] + ph["box"]["w"])) <= 2.0
                                and abs(bd["box"]["y"] - ph["box"]["y"]) <= 2.0)
            c.ok(at_right and all(at_right), "🔍 는 각 사진의 우상단 모서리에 붙는다", str(at_right))
            page.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "memo_cover_screen.png"))

            # 사진 몸통(글자 위)을 누르면 → 라이트박스가 아니라 글 수정
            ph0 = m["photos"][0]["box"]
            page.evaluate("() => { const a = document.activeElement; if (a) a.blur(); }")
            page.mouse.click(ph0["x"] + ph0["w"] * 0.5, ph0["y"] + min(18, ph0["h"] * 0.4))
            page.wait_for_timeout(350)
            m1 = page.evaluate(MEASURE_LAYERS)
            c.ok(m1["focus"] == "wd-wm-input", "사진이 덮은 자리를 눌러도 글 입력칸에 초점이 간다", m1["focus"])
            c.ok(not m1["lbOpen"], "그때 크게 보기(라이트박스)는 열리지 않는다")
            page.keyboard.type(" · 사진 위에서 쓴 줄", delay=8)
            page.wait_for_timeout(700)
            note = page.evaluate("async () => (await NurungjiTest.weekMemoDebug('2026-11-29')).note")
            c.ok("사진 위에서 쓴 줄" in note, "사진 위에서 쓴 글이 그대로 저장된다", repr(note[-20:]))

            # 🔍 를 누르면 크게 보기
            page.evaluate("() => { const a = document.activeElement; if (a) a.blur(); }")
            page.wait_for_timeout(150)
            page.locator("#wdPage .wd-wm-zoom").first.click()
            page.wait_for_timeout(500)
            lb = page.evaluate("() => ({ open: !document.querySelector('#lightbox').classList.contains('hidden'),"
                               " d: NurungjiTest.lightboxDebug() })")
            c.ok(lb["open"] and lb["d"]["cat"] == "week", "🔍 를 누르면 그 메모 사진이 크게 열린다",
                 json.dumps({"open": lb["open"], "cat": lb["d"]["cat"]}, ensure_ascii=False))
            page.screenshot(path=str(SHOT / "memo_cover_lightbox.png"))
            page.locator('#lightbox [data-close="lightbox"]').click()
            page.wait_for_timeout(300)

            # 사진 배치 ON — 🔍 숨고 사진을 직접 골라 끈다
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(400)
            c.ok(page.evaluate("() => getComputedStyle(document.querySelector('.wd-wm-zooms')).display") == "none",
                 "사진 배치 중에는 🔍 가 숨는다")
            c.ok(page.evaluate("() => getComputedStyle(document.querySelector('#wdPage .wd-wm .wd-ph')).pointerEvents") == "auto",
                 "사진 배치 중에는 사진이 포인터를 받는다(끌기·선택)")
            page.locator("#wdPage .wd-wm .wd-ph").first.click()
            page.wait_for_timeout(250)
            c.ok(page.evaluate("() => !!document.querySelector('#wdPage .wd-wm .wd-ph.sel')"),
                 "사진을 눌러 선택할 수 있다")
            lay0 = page.evaluate("async () => { const w = await NurungjiTest.weekMemoDebug('2026-11-29');"
                                 " const p = (w.photos || []).find(x => x.id === 'wm-0'); return p ? p.layout : null; }")
            bb = page.locator("#wdPage .wd-wm .wd-ph").first.bounding_box()
            page.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
            page.mouse.down()
            page.mouse.move(bb["x"] + bb["width"] / 2 - 24, bb["y"] + bb["height"] / 2 - 30, steps=10)
            page.mouse.up()
            page.wait_for_timeout(600)
            lay1 = page.evaluate("async () => { const w = await NurungjiTest.weekMemoDebug('2026-11-29');"
                                 " const p = (w.photos || []).find(x => x.id === 'wm-0'); return p ? p.layout : null; }")
            c.ok(lay1 and lay0 and (abs(lay1["x"] - lay0["x"]) > 0.5 or abs(lay1["y"] - lay0["y"]) > 0.5),
                 "사진 배치 중에는 끌어 옮긴 자리가 저장된다",
                 json.dumps({"before": lay0, "after": lay1}, ensure_ascii=False))
            c.ok(page.evaluate("() => getComputedStyle(document.querySelector('#wdPage .wd-wm .wd-wm-input')).pointerEvents") == "none",
                 "사진 배치 중에는 글 입력이 잠깐 꺼진다")
            page.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "memo_cover_photomode.png"))
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.wait_for_timeout(300)

            # PDF — 글자가 사진 위
            page.evaluate("async () => { await NurungjiTest.buildWeekPrintHere(); }")
            page.wait_for_timeout(600)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(600)
            pdf = page.evaluate(PDF_LAYERS)
            c.ok(pdf["found"], "주간 PDF 에 MEMO 칸이 있다")
            if pdf["found"]:
                c.ok(int(pdf["noteZ"]) > int(pdf["layerZ"]),
                     "PDF 도 글자가 사진 위(z-index)에 찍힌다", "note %s · layer %s" % (pdf["noteZ"], pdf["layerZ"]))
                c.ok("rgba" in (pdf["noteBg"] or "") and (pdf["noteBg"] or "").replace(" ", "").endswith(",0.72)"),
                     "PDF 글자 뒤에도 종이색을 깔아 읽힌다", pdf["noteBg"])
                c.ok("렌터카 반납" in (pdf["note"] or ""), "PDF 에 메모 글이 벡터 텍스트로 찍힌다",
                     (pdf["note"] or "")[:28])
                c.ok(pdf["photos"] == 2, "PDF 에 메모 사진 2장이 찍힌다", str(pdf["photos"]))
                page.locator("#yearPrint .year-page").first.screenshot(path=str(SHOT / "memo_cover_pdf.png"))
            page.evaluate("() => { NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")
            c.ok(not errs, "768 스크립트 오류 없음", "; ".join(errs[:3]))

            # ============================================================
            print("\nB. 연말·연초 경계 주간 weekMemo (2번)")
            ctxb, pb, errsb = load()
            pb.evaluate(BOUNDARY_SEED)
            pb.reload(wait_until="load")
            pb.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            pb.wait_for_timeout(800)

            pb.evaluate("async () => { await NurungjiTest.goWeekOf('2027-01-01'); }")
            pb.wait_for_timeout(700)
            w1 = pb.evaluate(WEEK_STATE)
            c.ok(w1["week"] == "2026-12-27", "1월 1일이 든 주는 12월 27일(일)에서 시작한다", w1["week"])
            c.ok("12월 마지막 주 메모" in (w1["note"] or ""), "그 주 MEMO 글(일요일 키)이 화면에 보인다",
                 repr((w1["note"] or "")[:30]))
            c.ok(w1["photos"] == 2 and w1["zooms"] == 2, "그 주 메모 사진 2장과 🔍 2개가 보인다",
                 json.dumps({"photos": w1["photos"], "zooms": w1["zooms"]}))

            probe = pb.evaluate("() => NurungjiTest.weekMemoCellProbe('2026-12-27')")
            c.ok(probe and "12월 마지막 주 메모" in (probe.get("note") or ""),
                 "조회 범위에 일요일 키가 없어도 날짜 키로 메모를 찾아 그린다",
                 json.dumps(probe, ensure_ascii=False)[:120])
            c.ok(probe and probe.get("photos") == 2 and probe.get("zooms") == 2,
                 "그때도 사진 2장·🔍 2개가 그려진다", json.dumps(probe, ensure_ascii=False)[:120])

            # 1년 PDF — 52번째 주(12.27~1.02)
            print("   2026년 1년 PDF 만드는 중…")
            pb.evaluate("async () => { await NurungjiTest.buildYearPrint(2026); }")
            pb.wait_for_timeout(1200)
            pb.evaluate("() => document.body.classList.add('year-preview')")
            pb.wait_for_timeout(600)
            yp = pb.evaluate(YEAR_PAGE)
            c.ok(yp["found"], "1년 PDF 에 52번째 주(12.27~1.02) 장이 있다", str(yp.get("pages")))
            if yp["found"]:
                c.ok("12월 마지막 주 메모" in (yp["note"] or ""), "그 장에 주간 메모 글이 찍힌다",
                     (yp["note"] or "")[:30])
                c.ok(yp["photos"] == 2, "그 장에 메모 사진 2장이 찍힌다", str(yp["photos"]))
                c.ok("신정 연휴 시작" in (yp["janText"] or ""),
                     "다음 해 1월 1일 기록도 빈 칸이 아니라 그 장에 찍힌다 (범위 +7일)",
                     (yp["janText"] or "")[:40])
            idx = pb.evaluate("""() => Array.from(document.querySelectorAll('#yearPrint .year-page'))
              .findIndex(p => { const r = p.querySelector('.yw-range');
                return r && r.textContent.indexOf('12.27') >= 0 && r.textContent.indexOf('1.02') >= 0; })""")
            if idx >= 0:
                pb.locator("#yearPrint .year-page").nth(idx).screenshot(path=str(SHOT / "year_week52.png"))
            pb.evaluate("() => { NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")
            pb.wait_for_timeout(400)

            # 내용 검색 — 주간 메모 글, 연도가 걸친 주
            pb.evaluate("() => NurungjiTest.openSearch()")
            pb.wait_for_timeout(400)
            pb.evaluate("() => { const s = document.querySelector('#searchYear'); s.value = '2026'; s.dispatchEvent(new Event('change')); }")
            pb.wait_for_timeout(250)
            r1 = pb.evaluate("async () => await NurungjiTest.search('마지막 주')")
            c.ok("weekmemo" in r1["kinds"], "검색 결과에 '주간 메모' 항목이 나온다", str(r1["kinds"]))
            c.ok(any("주간 메모" in x for x in r1["first"]), "주간 메모 글이 검색에 걸린다",
                 json.dumps(r1["first"], ensure_ascii=False)[:120])
            r2 = pb.evaluate("async () => await NurungjiTest.search('연말연초 경계')")
            c.ok("weekmemo" in r2["kinds"],
                 "연도가 걸친 주(일 2025-12-28 → 목 2026-01-01)도 2026년 검색에서 찾는다", str(r2["kinds"]))
            # 결과를 누르면 그 주 종이로 — 연도가 걸친 주(2025-12-28) 행
            pb.evaluate("() => { const b = Array.from(document.querySelectorAll('#searchResults .sr-row'))"
                        ".find(x => x.dataset.kind === 'weekmemo' && x.dataset.date === '2025-12-28');"
                        " if (b) b.click(); }")
            pb.wait_for_timeout(900)
            w2 = pb.evaluate(WEEK_STATE)
            c.ok(w2["view"] == "week" and w2["page"] == "week" and w2["week"] == "2025-12-28",
                 "검색 결과를 누르면 그 주 종이로 간다", json.dumps(w2, ensure_ascii=False))
            c.ok("연말연초 경계 메모" in (w2["note"] or ""), "그 MEMO 칸에 찾은 글이 그대로 있다",
                 repr((w2["note"] or "")[:26]))
            # 12월 마지막 주 행도 그 주 종이로
            pb.evaluate("() => NurungjiTest.openSearch()")
            pb.wait_for_timeout(300)
            pb.evaluate("() => { const s = document.querySelector('#searchYear'); s.value = '2026'; s.dispatchEvent(new Event('change')); }")
            pb.wait_for_timeout(200)
            pb.evaluate("async () => await NurungjiTest.search('마지막 주')")
            pb.evaluate("() => { const b = Array.from(document.querySelectorAll('#searchResults .sr-row'))"
                        ".find(x => x.dataset.kind === 'weekmemo' && x.dataset.date === '2026-12-27');"
                        " if (b) b.click(); }")
            pb.wait_for_timeout(900)
            w3 = pb.evaluate(WEEK_STATE)
            c.ok(w3["week"] == "2026-12-27" and "12월 마지막 주 메모" in (w3["note"] or ""),
                 "12월 마지막 주 주간 메모 행도 그 주 종이로 간다", json.dumps(w3, ensure_ascii=False)[:90])
            c.ok("12월 마지막 주 메모" in (w3["note"] or ""), "그 MEMO 칸에 찾은 글이 그대로 있다",
                 repr((w3["note"] or "")[:26]))

            # 백업 · 복원
            bk = pb.evaluate("""async () => {
              const b = await NurungjiTest.buildBackup();
              const a = (b.days || []).find(d => d.date === '2026-12-27') || {};
              const c = (b.days || []).find(d => d.date === '2025-12-28') || {};
              await NurungjiTest.applyBackup(b, 'merge');
              const d1 = await NurungjiTest.getDay('2026-12-27');
              const d2 = await NurungjiTest.getDay('2025-12-28');
              return {
                note: a.weekMemo ? a.weekMemo.note : '',
                photos: a.weekMemo ? (a.weekMemo.photos || []).length : 0,
                layout: a.weekMemo && a.weekMemo.photos && a.weekMemo.photos[0] ? a.weekMemo.photos[0].layout : null,
                cross: c.weekMemo ? c.weekMemo.note : '',
                after: d1.weekMemo ? d1.weekMemo.note : '',
                afterPhotos: d1.weekMemo ? (d1.weekMemo.photos || []).length : 0,
                crossAfter: d2.weekMemo ? d2.weekMemo.note : ''
              };
            }""")
            c.ok("12월 마지막 주 메모" in (bk["note"] or ""), "백업에 12월 마지막 주 MEMO 글이 실린다",
                 repr((bk["note"] or "")[:24]))
            c.ok(bk["photos"] == 2 and bk["layout"] and abs(float(bk["layout"].get("x", 0)) - 6) < 0.01,
                 "백업에 그 주 사진 2장과 좌표(layout)가 실린다",
                 json.dumps({"photos": bk["photos"], "layout": bk["layout"]}, ensure_ascii=False))
            c.ok("연말연초 경계 메모" in (bk["cross"] or ""), "연도가 걸친 주의 MEMO 도 백업에 실린다",
                 repr((bk["cross"] or "")[:22]))
            c.ok("12월 마지막 주 메모" in (bk["after"] or "") and bk["afterPhotos"] == 2,
                 "백업을 복원해도 그 주 MEMO 글·사진이 남는다",
                 json.dumps({"note": (bk["after"] or "")[:16], "photos": bk["afterPhotos"]}, ensure_ascii=False))
            c.ok("연말연초 경계 메모" in (bk["crossAfter"] or ""), "복원 뒤에도 연도가 걸친 주 MEMO 가 남는다")
            c.ok(not errsb, "768(경계) 스크립트 오류 없음", "; ".join(errsb[:3]))
            pb.screenshot(path=str(SHOT / "boundary_week.png"))

            # ============================================================
            print("\nC. PWA 서비스 워커 — 새 버전 즉시 반영 (4번)")
            sw_src = (WWW / "sw.js").read_text(encoding="utf-8")
            c.ok("self.skipWaiting()" in sw_src, "sw.js 가 install 에서 skipWaiting() 을 부른다")
            c.ok("self.clients.claim()" in sw_src, "sw.js 가 activate 에서 clients.claim() 을 부른다")
            c.ok("'SKIP_WAITING'" in sw_src, "sw.js 가 'SKIP_WAITING' 메시지를 받는다")
            ver = re.search(r'versionName\s*=\s*"([^"]+)"', (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")).group(1)
            c.ok(("nurungji-diary-%s" % ver) in sw_src, "새 캐시 이름은 nurungji-diary-%s" % ver, "")

            ctxs, ps, errss = load(1024, 768)
            msgs = []
            ps.on("console", lambda m: msgs.append(m.text))
            ps.evaluate("""async () => {
              window.__swMsgs = [];
              navigator.serviceWorker.addEventListener('message', e => { window.__swMsgs.push(e.data); });
              const reg = await navigator.serviceWorker.register('./sw.js?probe=1', { updateViaCache: 'none' });
              window.__swReg = reg;
              NurungjiSync.sw.watch(reg);
              return true;
            }""")
            ps.wait_for_function("() => !!navigator.serviceWorker.controller", timeout=20000)
            c.ok(True, "sw.js 를 등록하고 이 페이지를 넘겨받는다 (clients.claim)")

            # 새 버전 배포 — sw.js 내용을 바꾸고 update()
            SwHandler.sw_text = sw_src + SW_V2_EXTRA
            ps.evaluate("async () => { await window.__swReg.update(); }")
            got = wait_for(ps, lambda: ps.evaluate("() => (window.__swMsgs || []).indexOf('SW_V2_ACTIVE') >= 0"), 20)
            c.ok(bool(got), "새 워커가 기다리지 않고 바로 활성화되어 이 페이지로 알린다 (skipWaiting)",
                 str(ps.evaluate("() => window.__swMsgs")))
            c.ok(bool(ps.evaluate("() => document.querySelector('.sw-update')")),
                 "새 버전이 준비되면 '새 버전이 준비되었습니다' 배너가 뜬다")
            banner = ps.evaluate("""() => { const b = document.querySelector('.sw-update');
              if (!b) return null; const r = b.getBoundingClientRect();
              return { text: b.textContent.replace(/\\s+/g, ' ').trim(),
                       btn: (b.querySelector('.swu-btn') || {}).textContent || '',
                       top: Math.round(r.top), width: Math.round(r.width) }; }""")
            c.ok(banner and "새 버전이 준비되었습니다" in banner["text"] and banner["btn"] == "새로고침",
                 "배너에 '새 버전이 준비되었습니다 · 새로고침' 이 있다",
                 json.dumps(banner, ensure_ascii=False))
            c.ok(banner and banner["top"] <= 40, "배너는 화면 위쪽에 붙는다", str(banner and banner["top"]))
            ps.screenshot(path=str(SHOT / "sw_update_banner.png"))
            SwHandler.sw_text = None

            # 새로고침 단추 — 페이지가 다시 열린다
            ps.evaluate("() => { window.__beforeReload = 1; }")
            try:
                with ps.expect_navigation(timeout=15000):
                    ps.click(".sw-update .swu-btn")
            except Exception as e:  # noqa: BLE001
                c.ok(False, "새로고침 단추가 페이지를 다시 연다", str(e)[:120])
            else:
                ps.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                gone = ps.evaluate("() => ({ flag: window.__beforeReload || 0, banner: !!document.querySelector('.sw-update') })")
                c.ok(gone["flag"] == 0, "새로고침 단추로 페이지가 실제로 다시 열린다", json.dumps(gone, ensure_ascii=False))
                ps.evaluate("() => NurungjiSync.sw.hideBanner()")
            # 강제로 띄운 배너도 닫힌다
            ps.evaluate("() => { NurungjiSync.sw.showBanner(); }")
            ps.wait_for_timeout(250)
            shown = ps.evaluate("() => !!document.querySelector('.sw-update')")
            ps.evaluate("() => { NurungjiSync.sw.hideBanner(); }")
            ps.wait_for_timeout(150)
            hidden = ps.evaluate("() => !!document.querySelector('.sw-update')")
            c.ok(shown and not hidden, "배너는 필요할 때만 떠 있고 닫을 수 있다",
                 json.dumps({"shown": shown, "afterHide": hidden}))
            c.ok(not errss, "SW 점검 스크립트 오류 없음", "; ".join(errss[:3]))

            for x in (ctx, ctxb, ctxs):
                x.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0 if c.summary() else 1


if __name__ == "__main__":
    sys.exit(main())
