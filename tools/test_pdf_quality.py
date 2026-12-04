#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📸 PDF 사진 화질 · 주간 A4 가로 한 장 점검 (Playwright · v1.3.9)

    python3 tools/test_pdf_quality.py

사용자 제보 두 가지를 실제 화면·실제 PDF 로 확인한다.

  1. PDF 저장 시 사진이 흐림
     원인 — PDF 를 만들 때 원본 대신 목록용 썸네일(긴 변 240px)을 넣었다.
     1080×2340 휴대폰 캡처가 PDF 에 111×240 으로 들어갔다.
     고침 — 현재 화면 PDF 2000px · 한 달 PDF 2000px · 1년 PDF 1400px 로
            저장된 원본에서 다시 뽑아 넣는다.

  2. 주간 화면에서 `현재 화면 PDF` 를 저장하면 A4 세로라 오른쪽 날짜 칸이 잘리고
     화면 버튼·월 메모가 같이 찍혔다 → 그 주간 장 한 장만 A4 가로로 찍는다.

확인하는 것
  A. 상수 — 화면 2000 / 한 달 2000 / 1년 1400
  B. 원본 → PDF 사진 변환 크기 (1080×2340 → 923×2000, 3000×2000 → 2000×1333, 작은 사진은 그대로)
  C. 일간 화면 `현재 화면 PDF` — 화면 속 사진이 2000px 로 바뀌고, 되돌리면 썸네일로 돌아온다
  D. 일간 화면 PDF — 실제 PDF 안의 사진이 2000px (썸네일 240px 아님)
  E. 한 달 PDF — 날짜 칸 사진 긴 변 2000px · 실제 PDF 페이지(가로)
  F. 1년 PDF — 날짜 칸 사진 긴 변 1400px
  G. 주간 `현재 화면 PDF` — A4 가로 한 장 · 그 주 7칸만 · 잘림 없음 · 버튼/월 메모 없음 · 사진 2000px
"""
import functools
import http.server
import json
import os
import pathlib
import socketserver
import sys
import threading

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run"
PORT = 8895

MM_PX = 96 / 25.4          # CSS 1mm = 3.7795px
PAPER_W = 283 * MM_PX      # 주간 종이 폭 (PDF 주간 장과 같은 값)
PAPER_H = 195.5 * MM_PX

# 점검용 사진 세 장 — 사용자가 말한 휴대폰 캡처 크기 + 더 큰 사진 + 작은 사진
PHOTOS = [
    {"id": "pa", "w": 1080, "h": 2340, "date": "2026-12-01"},   # 휴대폰 캡처 (세로)
    {"id": "pb", "w": 3000, "h": 2000, "date": "2026-12-01"},   # 원본이 큰 카메라 사진
    {"id": "pc", "w": 800, "h": 600, "date": "2026-11-30"},     # 작은 사진 — 늘리지 않는다
]

SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  // 사진 — 눈금이 또렷한 표 (흐려졌는지 눈으로도 보이게)
  const make = async (w, h) => {
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);
    g.fillStyle = '#123a6b'; g.fillRect(0, 0, w, h * 0.05);
    g.strokeStyle = '#111'; g.lineWidth = Math.max(3, w * 0.004);
    for (let i = 1; i < 10; i++) {
      const y = h * i / 10;
      g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.stroke();
      g.fillStyle = '#111'; g.font = `${Math.max(12, Math.round(h * 0.012))}px sans-serif`;
      g.fillText(`LINE ${i} · ${w}x${h}`, w * 0.04, y - h * 0.006);
    }
    g.strokeStyle = '#8a1010';
    [0.16, 0.5, 0.84].forEach(f => { g.beginPath(); g.moveTo(w * f, 0); g.lineTo(w * f, h); g.stroke(); });
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.92));
    const tc = document.createElement('canvas');
    const k = Math.min(1, 240 / Math.max(w, h)); tc.width = Math.round(w * k); tc.height = Math.round(h * k);
    tc.getContext('2d').drawImage(c, 0, 0, tc.width, tc.height);
    const tBlob = await new Promise(r => tc.toBlob(r, 'image/jpeg', 0.7));
    return { blob, tBlob };
  };
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const byDate = {};
  for (const p of opt.photos) (byDate[p.date] = byDate[p.date] || []).push(p);
  const rows = [];
  const photoRecs = [];
  for (const date of Object.keys(byDate)) {
    const list = [];
    for (const p of byDate[date]) {
      const { blob, tBlob } = await make(p.w, p.h);
      photoRecs.push({ id: p.id, day: date, cat: 'day', blob, thumb: tBlob, w: p.w, h: p.h, ts: Date.now() });
      list.push({ id: p.id, w: p.w, h: p.h, ts: Date.now() });
    }
    rows.push(mk(date, {
      memo: date + ' 점검용 기록',
      schedules: [{ id: 's1', time: '09:30', title: '아침 회의', done: false },
                  { id: 's2', time: '15:40', title: '방송 기술 점검', done: false }],
      photos: list,
      account: { amount: '7000', profit: '', pension: '', isa: '', note: '', photos: [], index: null }
    }));
  }
  // 계좌 화면 사진도 하나 (현재 화면 PDF 가 일간 화면 사진을 모두 2000px 로 올리는지)
  const accDay = rows[0];
  await new Promise(r => { const t = db.transaction(['days','photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    photoRecs.forEach(p => t.objectStore('photos').put(p));
    t.oncomplete = r; });
  db.close();
  return rows.map(r => r.date);
}"""

MEASURE_BLOB = r"""async (args) => {
  const rec = await window.NurungjiTest.getPhoto(args.pid);
  const want = args.max || 0;
  const blob = want ? await window.NurungjiTest.pdfPhotoBlob(rec, want)
                    : rec.blob;
  const url = URL.createObjectURL(blob);
  const img = new Image();
  img.src = url;
  try { await img.decode(); } catch (e) { /* 무시 */ }
  const out = { w: img.naturalWidth, h: img.naturalHeight, bytes: blob.size, type: blob.type };
  URL.revokeObjectURL(url);
  return out;
}"""

MEASURE_SCREEN = r"""() => {
  const out = {};
  document.querySelectorAll('#photoGrid img[data-pid], #accPhotoGrid img[data-pid]').forEach(img => {
    out[img.dataset.pid] = { w: img.naturalWidth, h: img.naturalHeight, src: img.src.slice(0, 12) };
  });
  return out;
}"""

MEASURE_THUMB = r"""async (args) => {
  const rec = await window.NurungjiTest.getPhoto(args.pid);
  const url = URL.createObjectURL(rec.thumb || rec.blob);
  const img = new Image();
  img.src = url;
  try { await img.decode(); } catch (e) { /* 무시 */ }
  const out = { w: img.naturalWidth, h: img.naturalHeight, bytes: (rec.thumb || rec.blob).size };
  URL.revokeObjectURL(url);
  return out;
}"""

MEASURE_PDFPAGE = r"""() => {
  const pages = Array.from(document.querySelectorAll('#yearPrint .year-page'));
  const photos = [];
  document.querySelectorAll('#yearPrint .yw-ph').forEach(ph => {
    const img = ph.querySelector('img');
    photos.push({ pid: ph.dataset.pid || '', w: img ? img.naturalWidth : 0, h: img ? img.naturalHeight : 0 });
  });
  return {
    pages: pages.length,
    hasMemoPage: document.querySelectorAll('#yearPrint .yp-memo').length,
    hasTabs: document.querySelectorAll('#yearPrint .yp-tab').length,
    hasButtons: document.querySelectorAll('#yearPrint button').length,
    hasTopbar: document.querySelectorAll('#yearPrint .topbar, #yearPrint .tabs').length,
    photos,
    pageRule: (document.querySelector('#pageRule') || {}).textContent || ''
  };
}"""

MEASURE_WEEKPAGE = r"""() => {
  const host = document.querySelector('#yearPrint');
  const pages = Array.from(host.querySelectorAll('.year-page'));
  const page = pages[0];
  if (!page) return { pages: 0 };
  const b = page.getBoundingClientRect();
  const cells = Array.from(page.querySelectorAll('.yw-day')).map(c => {
    const cb = c.getBoundingClientRect();
    const img = c.querySelector('.yw-ph img');
    return { date: c.dataset.date, left: +cb.left.toFixed(1), right: +cb.right.toFixed(1),
             top: +cb.top.toFixed(1), bottom: +cb.bottom.toFixed(1),
             nat: img ? { w: img.naturalWidth, h: img.naturalHeight } : null };
  });
  const imgs = Array.from(page.querySelectorAll('.yw-ph img')).map(i => ({ w: i.naturalWidth, h: i.naturalHeight }));
  return {
    pages: pages.length,
    cls: page.className,
    w: +b.width.toFixed(1), h: +b.height.toFixed(1),
    left: +b.left.toFixed(1), right: +b.right.toFixed(1),
    top: +b.top.toFixed(1), bottom: +b.bottom.toFixed(1),
    paper: { w: +(283 * 96 / 25.4).toFixed(1), h: +(195.5 * 96 / 25.4).toFixed(1) },
    scrollW: page.scrollWidth, clientW: page.clientWidth,
    cells, imgs,
    memoTab: page.querySelectorAll('.yp-tab.memo').length,
    memoCell: page.querySelectorAll('.yw-memo-head').length,
    hasMemoPage: host.querySelectorAll('.yp-memo').length,
    hasButtons: host.querySelectorAll('button').length,
    hasTopbar: host.querySelectorAll('.topbar, .tabs, .week-bar').length,
    rule: (document.querySelector('#pageRule') || {}).textContent || '',
    bodyClass: document.body.className,
    appHidden: getComputedStyle(document.querySelector('.app')).display
  };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def pdf_images(path):
    """PDF 안에 실제로 들어간 사진 크기 — (페이지, 가로, 세로) 목록"""
    import fitz
    out = []
    doc = fitz.open(str(path))
    for i, page in enumerate(doc):
        for x in page.get_images(full=True):
            out.append({"page": i + 1, "w": x[2], "h": x[3]})
    sizes = [{"w": round(p.rect.width, 1), "h": round(p.rect.height, 1)} for p in doc]
    n = doc.page_count
    doc.close()
    return out, sizes, n


def render_pdf_png(path, out_prefix, zoom=150 / 72):
    import fitz
    doc = fitz.open(str(path))
    paths = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        p = f"{out_prefix}_p{i + 1}.png"
        pix.save(p)
        paths.append(p)
    doc.close()
    return paths


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    fails, checks = [], []
    errs = []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)
        print(("  ✅ " if cond else "  ❌ ") + name + (("  — " + detail) if detail else ""))

    def longside(o):
        return max(o["w"], o["h"]) if o else 0

    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.evaluate(SEED, {"photos": PHOTOS})
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.wait_for_timeout(600)

            # ── A. 상수 ────────────────────────────────────────────────────
            print("\n[A] PDF 사진 크기 기준")
            mx = page.evaluate("() => window.NurungjiTest.pdfPhotoMax()")
            ok("현재 화면 PDF = 2000px", mx.get("screen") == 2000, str(mx.get("screen")))
            ok("한 달 PDF = 2000px", mx.get("month") == 2000, str(mx.get("month")))
            ok("1년 PDF = 1400px (메모리 고려)", mx.get("year") == 1400, str(mx.get("year")))

            # ── B. 원본 → PDF 사진 ────────────────────────────────────────
            print("\n[B] 원본 → PDF 사진 크기")
            a2000 = page.evaluate(MEASURE_BLOB, {"pid": "pa", "max": 2000})
            ok("1080×2340 캡처 → 2000px (923×2000)", (a2000["w"], a2000["h"]) == (923, 2000),
               f'{a2000["w"]}×{a2000["h"]}')
            a1400 = page.evaluate(MEASURE_BLOB, {"pid": "pa", "max": 1400})
            ok("같은 캡처 → 1400px (646×1400)", (a1400["w"], a1400["h"]) == (646, 1400),
               f'{a1400["w"]}×{a1400["h"]}')
            b2000 = page.evaluate(MEASURE_BLOB, {"pid": "pb", "max": 2000})
            ok("3000×2000 사진 → 2000×1333", (b2000["w"], b2000["h"]) == (2000, 1333),
               f'{b2000["w"]}×{b2000["h"]}')
            c2000 = page.evaluate(MEASURE_BLOB, {"pid": "pc", "max": 2000})
            ok("작은 사진(800×600)은 늘리지 않음", (c2000["w"], c2000["h"]) == (800, 600),
               f'{c2000["w"]}×{c2000["h"]}')
            brows = page.evaluate(MEASURE_THUMB, {"pid": "pa"})
            ok("예전 목록용 썸네일은 111×240", (brows["w"], brows["h"]) == (111, 240),
               f'썸네일 {brows["w"]}×{brows["h"]}')
            # 원본을 읽을 수 없는 사진(깨진 파일)은 목록용 썸네일로라도 PDF 에 넣는다
            bad = page.evaluate("""async () => {
              const orig = await window.NurungjiTest.getPhoto('pa');
              const bad = new Blob([new Uint8Array([1, 2, 3, 4, 5])], { type: 'image/jpeg' });
              const rec = Object.assign({}, orig, { id: 'pbad', blob: bad, w: 1080, h: 2340 });
              const out = await window.NurungjiTest.pdfPhotoBlob(rec, 2000);
              if (!out) return null;
              const u = URL.createObjectURL(out);
              const im = new Image(); im.src = u;
              try { await im.decode(); } catch (e) { /* 무시 */ }
              const o = { w: im.naturalWidth, h: im.naturalHeight, size: out.size };
              URL.revokeObjectURL(u);
              return o;
            }""")
            ok("원본이 깨진 사진은 썸네일로 대신 — 빈 칸이 되지 않음",
               bool(bad) and (bad["w"], bad["h"]) == (111, 240), json.dumps(bad, ensure_ascii=False))

            # ── C. 일간 화면 `현재 화면 PDF` ──────────────────────────────
            print("\n[C] 일간 화면 — 현재 화면 PDF 사진")
            page.evaluate("async () => { await window.NurungjiTest.goDay('2026-12-01'); }")
            page.wait_for_timeout(900)
            before = page.evaluate(MEASURE_SCREEN)
            ok("화면은 원래 썸네일(240px)", longside(before.get("pa")) == 240,
               f'pa {before.get("pa")}')
            page.evaluate("async () => { await window.NurungjiTest.upgradeScreenPhotosForPdf(2000); }")
            page.wait_for_timeout(400)
            after = page.evaluate(MEASURE_SCREEN)
            ok("인쇄 직전 화면 사진 = 2000px", longside(after.get("pa")) == 2000,
               f'pa {after.get("pa")}')
            ok("큰 사진도 2000px 로 줄여 들어감", longside(after.get("pb")) == 2000,
               f'pb {after.get("pb")}')
            ok("작은 사진은 그대로", longside(after.get("pc")) == 800 or "pc" not in after,
               f'pc {after.get("pc")}')
            # 주간 종이 사진은 v1.3.12 부터 화면에서도 선명한 사본을 쓴다 (240px 썸네일이 아니다).
            # 인쇄용 승격(upgradeScreenPhotosForPdf)과는 별개로 주간 장은 늘 원본/2000px 이다.
            week_img = page.evaluate("""() => {
              const im = document.querySelector('#wdPage .wd-ph img');
              return im ? im.naturalWidth : 0;
            }""")
            ok("숨은 주간 화면 사진도 선명한 사본 — 썸네일 240px 아님 (v1.3.12)",
               week_img == 0 or week_img > 240, f'주간 사진 폭 {week_img}px')
            # 인쇄할 때 숨은 월 메모 화면이 같이 찍히지 않는다
            page.emulate_media(media="print")
            disp = page.evaluate("""() => ({
              memo: getComputedStyle(document.querySelector('#memoView')).display,
              day: getComputedStyle(document.querySelector('#dayView')).display,
              week: getComputedStyle(document.querySelector('#weekDiary')).display
            })""")
            ok("인쇄에서 숨은 월 메모 화면은 빠진다", disp.get("memo") == "none", str(disp))
            ok("인쇄에서 지금 보는 일간 화면은 나온다", disp.get("day") != "none", str(disp))
            page.emulate_media(media=None)      # 인쇄 미디어 흉내를 풀어 둔다

            # ── D. 일간 화면 PDF (실제 PDF 안 사진 크기) ─────────────────
            print("\n[D] 일간 화면 PDF — 실제 PDF 안 사진")
            day_pdf = SHOT / "v139_day_screen.pdf"
            page.pdf(path=str(day_pdf), format="A4", print_background=True)
            imgs, sizes, n = pdf_images(day_pdf)
            biggest = max((longside(i) for i in imgs), default=0)
            ok("PDF 저장 성공", n >= 1, f"{n}쪽")
            ok("PDF 안 사진이 240px 썸네일이 아님 (인쇄 해상도로 다시 뽑힘)", biggest >= 1200,
               f"가장 큰 사진 {biggest}px (썸네일 240px)")
            page.evaluate("() => window.NurungjiTest.restoreScreenPdfPhotos()")
            page.wait_for_timeout(300)
            back = page.evaluate(MEASURE_SCREEN)
            ok("인쇄가 끝나면 화면은 다시 썸네일", longside(back.get("pa")) == 240,
               f'pa {back.get("pa")}')
            page.evaluate("async () => { await window.NurungjiTest.upgradeScreenPhotosForPdf(2000); }")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "v139_day_screen.png"))
            page.evaluate("() => window.NurungjiTest.restoreScreenPdfPhotos()")

            # ── E. 한 달 PDF ────────────────────────────────────────────
            print("\n[E] 한 달 PDF (2026년 12월)")
            page.evaluate("async () => { await window.NurungjiTest.buildMonthPrint(2026, 12); }")
            page.wait_for_timeout(600)
            m = page.evaluate(MEASURE_PDFPAGE)
            ph = {x["pid"]: x for x in m["photos"]}
            ok("한 달 PDF — 캡처 사진 2000px", longside(ph.get("pa")) == 2000, f'pa {ph.get("pa")}')
            ok("한 달 PDF — 큰 사진 2000px", longside(ph.get("pb")) == 2000, f'pb {ph.get("pb")}')
            ok("한 달 PDF — 작은 사진 그대로", longside(ph.get("pc")) == 800, f'pc {ph.get("pc")}')
            ok("한 달 PDF — 6장(주 5 + 메모 1)", m["pages"] == 6, f'{m["pages"]}장')
            month_pdf = SHOT / "v139_month.pdf"
            page.pdf(path=str(month_pdf), prefer_css_page_size=True, print_background=True)
            imgs, sizes, n = pdf_images(month_pdf)
            ok("한 달 PDF 실제 파일 — 가로 A4 6쪽", n == 6 and all(s["w"] > s["h"] for s in sizes),
               f'{n}쪽 · {sizes[0] if sizes else None}')
            big = max((longside(i) for i in imgs), default=0)
            ok("한 달 PDF 안 사진 ≥ 1400px", big >= 1400, f"가장 큰 사진 {big}px")
            shots = render_pdf_png(month_pdf, str(SHOT / "v139_month"))
            page.evaluate("() => { document.body.classList.add('year-preview'); }")
            page.wait_for_timeout(500)

            # ── F. 1년 PDF ──────────────────────────────────────────────
            print("\n[F] 1년 PDF (2026년)")
            page.evaluate("async () => { await window.NurungjiTest.buildYearPrint(2026); }")
            page.wait_for_timeout(800)
            y = page.evaluate(MEASURE_PDFPAGE)
            phy = {x["pid"]: x for x in y["photos"]}
            ok("1년 PDF — 캡처 사진 1400px", longside(phy.get("pa")) == 1400, f'pa {phy.get("pa")}')
            ok("1년 PDF — 큰 사진 1400px", longside(phy.get("pb")) == 1400, f'pb {phy.get("pb")}')
            ok("1년 PDF — 64장(주 52 + 메모 12)", y["pages"] == 64, f'{y["pages"]}장')

            # ── G. 주간 `현재 화면 PDF` = A4 가로 한 장 ──────────────────
            print("\n[G] 주간 화면 — 현재 화면 PDF (A4 가로 한 장)")
            page.evaluate("() => { document.body.classList.remove('year-preview'); }")
            page.evaluate("async () => { await window.NurungjiTest.goWeekOf('2026-12-01'); }")
            page.wait_for_timeout(900)
            page.screenshot(path=str(SHOT / "v139_week_screen.png"))
            r = page.evaluate("async () => await window.NurungjiTest.buildWeekPrintHere()")
            page.wait_for_timeout(600)
            # 인쇄 장은 화면에서 숨어 있다 → 자리를 재려고만 잠시 화면에 펼친다 (year-preview)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(700)
            page.screenshot(path=str(SHOT / "v139_week_print_preview.png"))
            w = page.evaluate(MEASURE_WEEKPAGE)
            ok("인쇄 장은 딱 1장", w["pages"] == 1, f'{w["pages"]}장')
            ok("주간 장(yp-week)만", "yp-week" in w["cls"], w["cls"])
            ok("이번 주 7칸 (11.29~12.05)",
               [c["date"] for c in w["cells"]] == ["2026-11-29", "2026-11-30", "2026-12-01",
                                                  "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"],
               str([c["date"] for c in w["cells"]]))
            ok("월 메모 장 없음", w["hasMemoPage"] == 0 and w["memoCell"] >= 1,
               f'memo 장 {w["hasMemoPage"]} · 종이 MEMO 칸 {w["memoCell"]}')
            ok("화면 버튼 없음", w["hasButtons"] == 0 and w["hasTopbar"] == 0,
               f'버튼 {w["hasButtons"]}개')
            ok("A4 가로 @page 규칙", "landscape" in w["rule"], w["rule"])
            ok("종이 크기 283×195.5mm", abs(w["w"] - w["paper"]["w"]) <= 2 and abs(w["h"] - w["paper"]["h"]) <= 2,
               f'{w["w"]}×{w["h"]}px')
            ok("가로로 넘치지 않음", w["scrollW"] <= w["clientW"] + 1,
               f'scroll {w["scrollW"]} / client {w["clientW"]}')
            right = max(c["right"] for c in w["cells"])
            ok("오른쪽 날짜 칸이 종이 안에 (잘리지 않음)", right <= w["right"] + 0.6,
               f'오른쪽 끝 {right} ≤ 종이 오른쪽 {w["right"]}')
            ok("칸이 종이 아래로 넘치지 않음", max(c["bottom"] for c in w["cells"]) <= w["bottom"] + 0.6,
               f'아래 끝 {max(c["bottom"] for c in w["cells"])} ≤ 종이 아래 {w["bottom"]}')
            ok("주간 PDF 사진 2000px", max((longside(i) for i in w["imgs"]), default=0) == 2000,
               str(w["imgs"]))
            week_pdf = SHOT / "v139_week.pdf"
            page.evaluate("() => document.body.classList.remove('year-preview')")
            page.wait_for_timeout(300)
            page.pdf(path=str(week_pdf), prefer_css_page_size=True, print_background=True)
            imgs, sizes, n = pdf_images(week_pdf)
            ok("주간 PDF 파일 — 1쪽 가로 A4", n == 1 and sizes[0]["w"] > sizes[0]["h"],
               f'{n}쪽 · {sizes[0] if sizes else None}')
            ok("주간 PDF 안 사진 ≥ 1400px", max((longside(i) for i in imgs), default=0) >= 1400,
               f'가장 큰 사진 {max((longside(i) for i in imgs), default=0)}px')
            wk_pngs = render_pdf_png(week_pdf, str(SHOT / "v139_week"))
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")
            page.wait_for_timeout(400)
            ok("인쇄 뒤 정리 — year-mode 해제·화면 그대로",
               page.evaluate("() => document.body.classList.contains('year-mode')") is False and
               page.query_selector("#wdPage .wd-grid") is not None, "")

            ok("자바스크립트 오류 없음", not errs, " / ".join(errs[:3]))
            browser.close()
    finally:
        httpd.shutdown()

    print("\n" + "=" * 60)
    passed = sum(1 for _, c, _ in checks if c)
    print(f"  점검 {passed}/{len(checks)} 통과")
    if fails:
        print("  실패: " + ", ".join(fails))
    print(f"  PDF·캡처: {SHOT}/v139_*")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
