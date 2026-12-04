#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📊 v1.3.11 — 주간 날짜 칸·모든 PDF 의 3칸 계좌 카드 미리보기

    python3 tools/preview_v1311_cards.py

찍는 것 (모두 실제 긴 금액 — 코스피 5,241.55 / 퇴직연금 327,277,968원 / ISA 90,030,110원)
  preview_v1311_week.png       주간 종이 보기 11.27 날짜 칸 (화면)
  preview_v1311_week_pdf.png   주간 `현재 화면 PDF` — A4 가로 한 장을 실제 PDF 로 찍어 렌더
  preview_v1311_day_pdf.png    일간 PDF — 계좌 카드 부분 (인쇄 모드)
  preview_v1311_year_pdf.png   1년 PDF — 11.27 날짜 칸 (실제 PDF 렌더에서 잘라 냄)

같이 찍는 점검용 그림
  preview_v1311_week_page.png  주간 종이 한 장 전체 (화면)
  preview_v1311_week_pdf_cell.png 주간 PDF 날짜 칸만
"""
import functools
import http.server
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
SHOT = ROOT
PORT = 8913

SEED = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '' }, shopping: [],
    account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    updatedAt: Date.now() }, s || {});
  const rows = [
    mk('2026-11-26', {
      shift: 'evening', weather: 'sun',
      schedules: [{ id: 'a0', time: '09:00', title: '오전 근무 준비', done: true }],
      meals: { lunch: '김치찌개 · 계란말이', dinner: '집밥', breakfast: '', snack: '' },
      account: {
        amount: '418,178,078', pension: '327,107,968', isa: '91,070,110', note: '', photos: [],
        index: { kospi: { value: 5518.27, diff: 61.2, pct: 1.12 },
                 kosdaq: { value: 700.4, diff: 4.1, pct: 0.59 },
                 at: '2026-11-26T15:30:00+09:00', source: 'naver', fetchedAt: Date.now() }
      }
    }),
    mk('2026-11-27', {
      shift: 'morning', weather: 'cloud',
      memo: '오전 근무 마지막 날. 쇼츠메이커 로고 자동 맞춤 마무리.',
      schedules: [{ id: 'a1', time: '09:00', title: '오전 근무 출근', done: true },
                  { id: 'a2', time: '11:00', title: '업무 로그 확인', done: true }],
      meals: { lunch: '김밥 · 라면', dinner: '', breakfast: '', snack: '' },
      account: {
        amount: '417,308,078', pension: '327,277,968', isa: '90,030,110', note: '', photos: [],
        index: { kospi: { value: 5241.55, diff: -276.72, pct: -5.01 },
                 kosdaq: { value: 690.12, diff: -10.28, pct: -1.47 },
                 at: '2026-11-27T15:30:00+09:00', source: 'naver', fetchedAt: Date.now() }
      }
    }),
    mk('2026-11-28', { account: { amount: '330,000,000', note: '', photos: [], index: null } })
  ];
  await new Promise(r => { const t = db.transaction(['days'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d)); t.oncomplete = r; });
  db.close();
  return rows.map(r => r.date);
}"""

FIXED_DATE = r"""(() => {
  const OFFSET = new Date('2026-11-29T10:00:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""

MEASURE = r"""(sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const cells = Array.from(el.querySelectorAll('.accq-c')).map(c => {
    const v = c.querySelector('.accq-v'), s = c.querySelector('.accq-s'), k = c.querySelector('.accq-k');
    return { k: k ? k.textContent : '', v: v ? v.textContent : '', s: s ? s.textContent : '',
             dark: c.classList.contains('dark'),
             cw: Math.round(c.getBoundingClientRect().width),
             vFs: v ? parseFloat(getComputedStyle(v).fontSize) : 0,
             sFs: s ? parseFloat(getComputedStyle(s).fontSize) : 0,
             overV: v ? v.scrollWidth - v.clientWidth : 0,
             overS: s ? s.scrollWidth - s.clientWidth : 0,
             overK: k ? k.scrollWidth - k.clientWidth : 0,
             h: Math.round(c.getBoundingClientRect().height) };
  });
  return { w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10,
           ch: Math.round(el.firstElementChild ? el.firstElementChild.getBoundingClientRect().height : 0),
           cells };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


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

    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ── 1. 주간 종이 보기 (화면) ──
            page = browser.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
            page.add_init_script(FIXED_DATE)
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.evaluate(SEED)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.wait_for_timeout(700)
            page.click('.tab[data-view="week"]')
            page.wait_for_timeout(300)
            if page.is_visible("#weekView"):
                page.click('#weekModeSeg [data-weekmode="diary"]')
            page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
            page.wait_for_timeout(900)
            print("주간 종이 칸:", MEASURE and page.evaluate(MEASURE, '#wdPage .wd-day[data-date="2026-11-27"] .wd-acc-line'))
            page.locator('#wdPage').screenshot(path=str(SHOT / "preview_v1311_week_page.png"))
            page.locator('#wdPage .wd-day[data-date="2026-11-27"]').screenshot(
                path=str(SHOT / "preview_v1311_week.png"))
            print("· preview_v1311_week.png / preview_v1311_week_page.png")

            # ── 2. 주간 `현재 화면 PDF` ──
            page.evaluate("async () => await window.NurungjiTest.buildWeekPrintHere()")
            page.wait_for_timeout(700)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(700)
            print("주간 PDF 칸:", page.evaluate(MEASURE, '#yearPrint .yw-day[data-date="2026-11-27"] .yw-acc-line'))
            page.locator('#yearPrint .year-page').first.screenshot(path=str(SHOT / "preview_v1311_week_pdf_page.png"))
            page.locator('#yearPrint .yw-day[data-date="2026-11-27"]').screenshot(
                path=str(SHOT / "preview_v1311_week_pdf_cell.png"))
            page.evaluate("() => document.body.classList.remove('year-preview')")
            page.wait_for_timeout(200)
            week_pdf = ROOT / "preview_run" / "v1311_week.pdf"
            page.pdf(path=str(week_pdf), prefer_css_page_size=True, print_background=False)
            pngs = render_pdf_png(week_pdf, str(SHOT / "preview_v1311_week_pdf"), zoom=2.2)
            if pngs:
                os.replace(pngs[0], SHOT / "preview_v1311_week_pdf.png")
                print("· preview_v1311_week_pdf.png (실제 PDF 렌더)")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")
            page.wait_for_timeout(300)

            # ── 3. 1년 PDF — 그 주 날짜 칸 ──
            page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
            page.wait_for_timeout(1100)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(700)
            print("1년 PDF 칸:", page.evaluate(MEASURE, '#yearPrint .yw-day[data-date="2026-11-27"] .yw-acc-line'))
            cell = page.locator('#yearPrint .yw-day[data-date="2026-11-27"]')
            cell.screenshot(path=str(SHOT / "preview_v1311_year_cell.png"))
            wk = page.evaluate("""() => {
                const p = [...document.querySelectorAll('.year-page[data-page^="week-"]')]
                  .find(x => x.querySelector('.yw-day[data-date="2026-11-27"]'));
                return p ? p.dataset.page : null; }""")
            if wk:
                pg = page.locator(f".year-page[data-page='{wk}']").first
                pg.screenshot(path=str(SHOT / "preview_v1311_year_page.png"))
            page.evaluate("() => document.body.classList.remove('year-preview')")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")
            page.wait_for_timeout(400)

            # 1년 PDF 한 장을 실제 인쇄로도 렌더 (칸 그림이 PDF 에서 같은지)
            page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026, {month: 11})")
            page.wait_for_timeout(900)
            month_pdf = ROOT / "preview_run" / "v1311_month.pdf"
            page.pdf(path=str(month_pdf), prefer_css_page_size=True, print_background=False)
            pngs = render_pdf_png(month_pdf, str(SHOT / "preview_run" / "v1311_year_pdf"), zoom=3.2)
            # 11.27 날짜 칸 — 실제 PDF 와 같은 인쇄 모드로 그 칸만 찍는다
            page.evaluate("() => document.body.classList.add('year-mode')")
            page.emulate_media(media="print")
            page.wait_for_timeout(500)
            cell = page.locator('#yearPrint .yw-day[data-date="2026-11-27"]')
            cell.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            cell.screenshot(path=str(SHOT / "preview_v1311_year_pdf.png"))
            page.emulate_media(media=None)
            page.evaluate("() => document.body.classList.remove('year-mode')")
            print("· preview_v1311_year_pdf.png (인쇄 모드 그 칸)")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")
            page.close()

            # ── 4. 일간 PDF — 계좌 카드 ──
            page2 = browser.new_page(viewport={"width": 412, "height": 900}, device_scale_factor=2)
            page2.add_init_script(FIXED_DATE)
            page2.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page2.evaluate(SEED)
            page2.reload(wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page2.wait_for_timeout(500)
            page2.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-27")
            page2.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
            page2.wait_for_timeout(900)
            page2.screenshot(path=str(SHOT / "preview_v1311_day_screen.png"))
            page2.emulate_media(media="print")
            page2.wait_for_timeout(400)
            page2.locator("#accStrip").screenshot(path=str(SHOT / "preview_v1311_day_pdf.png"))
            page2.emulate_media(media=None)
            day_pdf = ROOT / "preview_run" / "v1311_day.pdf"
            page2.pdf(path=str(day_pdf), format="A4", print_background=False)
            render_pdf_png(day_pdf, str(SHOT / "preview_v1311_day_pdf_page"))
            print("· preview_v1311_day_pdf.png / preview_v1311_day_pdf_page_p1.png")
            page2.close()
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    sys.exit(main())
