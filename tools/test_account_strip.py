#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📊 계좌내역 ‘한 줄 3칸’ 점검 (Playwright · v1.3.10)

    python3 tools/test_account_strip.py            # 점검 + 스크린샷·PDF

사용자 요청: "다이어리 어플은 계좌내역란을 사진처럼은안될까 / 한줄로"
 — 코스피 | 계좌1 | 계좌2 가 사진처럼 한 줄 3칸으로, 위에는 큰 수치, 아래에는
   전일 대비·수익률(상승 빨강 · 하락 파랑)이 들어가야 한다.

확인하는 것
  A. 일간 화면 — 폭 412·360·320 에서 3칸이 한 줄, 넘침 없음, 세 칸 글자 크기 같음
  B. 하락은 파랑 / 상승은 빨강, 셋째 칸(ISA)은 짙은 남색 판
  C. 값이 없을 때 — ‘—’ · ‘지수 없음’ 으로 자리를 지키고 두 줄로 밀리지 않음
  D. 큰 금액(3억 2,727만 등)에서도 한 줄 — 글자만 줄고 칸은 그대로
  E. 주간 종이 보기 — 날짜 칸 자금현황도 3칸(grid) 한 줄, 칸 안에 다 들어감
  F. 주간 `현재 화면 PDF` — 3칸 한 줄 + A4 가로 한 장 (렌더 PNG)
  G. 1년 PDF — 그 주 날짜 칸 자금현황 3칸 한 줄
  H. 옛 기록(총액만 있는 날)은 총액 한 칸으로 넓게, 데이터 호환 유지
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
PORT = 8902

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
    // 전날 — 전일 대비·수익률의 기준
    mk('2026-11-26', {
      shift: 'off',
      account: {
        amount: '318,725,000', pension: '236,500,000', isa: '82,225,000', note: '', photos: [],
        index: { kospi: { value: 5518.27, diff: 61.2, pct: 1.12 }, kosdaq: { value: 700.4, diff: 4.1, pct: 0.59 },
                 at: '2026-11-26T15:30:00+09:00', source: 'naver', fetchedAt: Date.now() }
      }
    }),
    // 실제 사진과 같은 큰 금액 — 하락(파랑) 도 같이 본다
    mk('2026-11-27', {
      shift: 'morning', memo: '장 마감 후 잔고 확인.',
      schedules: [{ id: 'a1', time: '09:00', title: '사무실 장비 점검', done: true }],
      account: {
        amount: '327,277,968', pension: '237,247,858', isa: '90,030,110', note: '', photos: [],
        index: { kospi: { value: 5241.55, diff: -276.72, pct: -5.01 }, kosdaq: { value: 690.12, diff: -10.28, pct: -1.47 },
                 at: '2026-11-27T15:30:00+09:00', source: 'naver', fetchedAt: Date.now() }
      }
    }),
    // 옛 기록 — 총액만 (호환 점검)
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

MEASURE_STRIP = r"""() => {
  const s = document.querySelector('#accStrip');
  if (!s) return null;
  const cells = Array.from(s.querySelectorAll('.acc-cell')).map(c => {
    const v = c.querySelector('.acc-v'), b = c.querySelector('.acc-s');
    const content = c.querySelector('.acc-cell, .acc-cbody') || c;
    return { k: c.querySelector('.acc-k').textContent, v: v.textContent, s: b.textContent,
             sCls: b.className, dark: c.classList.contains('dark'),
             cellW: Math.round(c.getBoundingClientRect().width),
             h: Math.round(c.getBoundingClientRect().height),
             vFs: parseFloat(getComputedStyle(v).fontSize), sFs: parseFloat(getComputedStyle(b).fontSize),
             vOver: v.scrollWidth - v.clientWidth, sOver: b.scrollWidth - b.clientWidth,
             vRight: Math.round(v.getBoundingClientRect().right - content.getBoundingClientRect().right) };
  });
  const r = s.getBoundingClientRect();
  return { cells, w: Math.round(r.width), h: Math.round(r.height),
           tops: cells.map(c => Math.round(c.h)) };
}"""

MEASURE_CELL_LINE = r"""(sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const kids = Array.from(el.children).map(k => {
    const kr = k.getBoundingClientRect();
    return { t: k.textContent, w: Math.round(kr.width), over: k.scrollWidth - k.clientWidth };
  });
  return { disp: getComputedStyle(el).display, h: Math.round(r.height), w: Math.round(r.width),
           lh: parseFloat(getComputedStyle(el).lineHeight), fs: parseFloat(getComputedStyle(el).fontSize),
           kids, cls: el.className };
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

    SHOT.mkdir(exist_ok=True)
    fails, checks, errs = [], [], []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)
        print(("  ✅ " if cond else "  ❌ ") + name + (("  — " + detail) if detail else ""))

    def one_line(strip):
        cs = strip["cells"]
        return (all(c["vOver"] <= 0 and c["sOver"] <= 0 for c in cs)
                and len({c["h"] for c in cs}) == 1
                and len({c["vFs"] for c in cs}) == 1)

    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in (412, 360, 320):
                print(f"\n[A] 일간 계좌 한 줄 3칸 — 폭 {width}px")
                page = browser.new_page(viewport={"width": width, "height": 900}, device_scale_factor=2)
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.add_init_script(FIXED_DATE)
                page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
                page.evaluate(SEED)
                page.reload(wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
                page.wait_for_timeout(500)
                page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-27")
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(900)
                strip = page.evaluate(MEASURE_STRIP)
                sc = strip["cells"]
                ok(f"{width}px — 3칸 (코스피·퇴직연금·ISA)",
                   len(sc) == 3 and sc[0]["k"] == "코스피" and "퇴직연금" in sc[1]["k"] and "ISA" in sc[2]["k"],
                   " / ".join(c["k"] for c in sc))
                ok(f"{width}px — 큰 수치가 칸 위, 전일 대비가 아래",
                   sc[1]["v"] == "237,247,858원" and sc[2]["v"] == "90,030,110원"
                   and "▲ +" in sc[1]["s"] and "%" in sc[1]["s"] and "▲ +" in sc[2]["s"],
                   json.dumps([(c["v"], c["s"]) for c in sc], ensure_ascii=False))
                ok(f"{width}px — 한 줄 유지 (넘침 0 · 세 칸 같은 크기)",
                   one_line(strip), json.dumps([[c["vOver"], c["sOver"], c["h"], c["vFs"]] for c in sc]))
                ok(f"{width}px — 내린 지수는 파랑 · 오른 계좌는 빨강 · 셋째 칸은 남색 판",
                   "down" in sc[0]["sCls"] and "up" in sc[1]["sCls"] and "up" in sc[2]["sCls"]
                   and sc[2]["dark"] is True, " / ".join(c["sCls"] for c in sc))
                ok(f"{width}px — 코스피 지수·등락률", sc[0]["v"] == "5,241.55" and "-276.72" in sc[0]["s"],
                   sc[0]["v"] + " | " + sc[0]["s"])
                ok(f"{width}px — 글자가 칸 밖으로 나가지 않음", all(c["vRight"] <= 1 for c in sc),
                   str([c["vRight"] for c in sc]))
                page.evaluate("() => document.querySelector('#accountCard').scrollIntoView({block:'start'})")
                page.wait_for_timeout(400)
                page.screenshot(path=str(SHOT / f"v1310_strip_{width}.png"))
                print(f"   · 미리보기 {SHOT}/v1310_strip_{width}.png")
                # 옛 기록(총액만) — 한 줄 그대로
                page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-28")
                page.wait_for_timeout(700)
                old = page.evaluate(MEASURE_STRIP)
                ok(f"{width}px — 값 없는 칸은 ‘—’ 로 자리 지킴",
                   old["cells"][1]["v"] == "—" and old["cells"][2]["v"] == "—"
                   and old["cells"][1]["s"] == "금액을 적으면 표시",
                   json.dumps([(c["v"], c["s"]) for c in old["cells"]], ensure_ascii=False))
                ok(f"{width}px — 지수 없는 날 ‘지수 없음’ 한 줄",
                   page.evaluate("() => { const e = document.querySelector('#stripKospi'); return e.textContent; }") == "—"
                   and page.evaluate("() => document.querySelector('#stripKospiS').textContent") == "지수 없음", "")
                page.evaluate("() => document.querySelector('#accountCard').scrollIntoView({block:'start'})")
                page.wait_for_timeout(400)
                page.screenshot(path=str(SHOT / f"v1310_strip_empty_{width}.png"))
                page.close()

            # ── A-2. 가로 화면(폰 돌리기) ──
            print("\n[A-2] 가로 화면에서도 한 줄 3칸")
            page = browser.new_page(viewport={"width": 915, "height": 412}, device_scale_factor=2)
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.add_init_script(FIXED_DATE)
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.evaluate(SEED)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.wait_for_timeout(500)
            page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-27")
            page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
            page.wait_for_timeout(800)
            land = page.evaluate(MEASURE_STRIP)
            ok("가로 — 3칸 한 줄", land and len(land["cells"]) == 3 and one_line(land)
               and all(c["vOver"] <= 0 and c["sOver"] <= 0 for c in land["cells"]),
               json.dumps([[c["vOver"], c["sOver"], c["vFs"]] for c in land["cells"]]) if land else "없음")
            ok("가로 — 수치가 화면 밖으로 안 나감", land and max(c["vRight"] for c in land["cells"]) <= 1,
               str([c["vRight"] for c in land["cells"]]) if land else "")
            page.evaluate("() => document.querySelector('#accountCard').scrollIntoView({block:'start'})")
            page.wait_for_timeout(400)
            page.screenshot(path=str(SHOT / "v1310_strip_landscape.png"))
            page.close()

            # ── E·F·G. 주간 종이 보기 · 주간 PDF · 1년 PDF ──
            print("\n[E] 주간 종이 보기 자금현황 3칸")
            page = browser.new_page(viewport={"width": 1400, "height": 1000}, device_scale_factor=2)
            page.on("pageerror", lambda e: errs.append(str(e)))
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
            page.wait_for_timeout(800)
            cell = page.evaluate(MEASURE_CELL_LINE, '#wdPage .wd-day[data-date="2026-11-27"] .wd-acc-line')
            ok("주간 칸 자금현황 — 3칸 한 줄", cell and cell["disp"] in ("grid", "flex") and len(cell["kids"]) == 3,
               json.dumps(cell["kids"], ensure_ascii=False) if cell else "없음")
            ok("주간 칸 자금현황 — 한 줄 (칸 높이 = 줄 높이)", cell and cell["h"] <= cell["lh"] * 1.6,
               f'{cell["h"]} vs {cell["lh"]}' if cell else "")
            ok("주간 칸 자금현황 — 잘리지 않음", cell and max(k["over"] for k in cell["kids"]) <= 0,
               str([k["over"] for k in cell["kids"]]) if cell else "")
            ok("주간 칸 자금현황 — 총·퇴직·ISA", cell and all(t in cell["kids"][0]["t"] for t in ("총",))
               and "퇴직" in cell["kids"][1]["t"] and "ISA" in cell["kids"][2]["t"],
               " | ".join(k["t"] for k in cell["kids"]) if cell else "")
            page.evaluate("() => document.querySelector('#wdPage .wd-day[data-date=\"2026-11-27\"]').scrollIntoView({block:'center'})")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "v1310_week_paper.png"))
            print(f"   · 미리보기 {SHOT}/v1310_week_paper.png")

            print("\n[F] 주간 `현재 화면 PDF`")
            page.evaluate("async () => await window.NurungjiTest.buildWeekPrintHere()")
            page.wait_for_timeout(700)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(700)
            pc = page.evaluate(MEASURE_CELL_LINE, '#yearPrint .yw-day[data-date="2026-11-27"] .yw-acc-line')
            ok("PDF 주간 장 — 3칸", pc and pc["disp"] in ("grid", "flex") and len(pc["kids"]) == 3,
               json.dumps(pc["kids"], ensure_ascii=False) if pc else "없음")
            ok("PDF 주간 장 — 한 줄 (넘침 없음)", pc and max(k["over"] for k in pc["kids"]) <= 0
               and pc["h"] <= pc["lh"] * 1.6, f'h {pc["h"]} / lh {pc["lh"]}' if pc else "")
            page.screenshot(path=str(SHOT / "v1310_week_pdf_preview.png"))
            week_pdf = SHOT / "v1310_week.pdf"
            page.evaluate("() => document.body.classList.remove('year-preview')")
            page.wait_for_timeout(300)
            page.pdf(path=str(week_pdf), prefer_css_page_size=True, print_background=True)
            import fitz
            doc = fitz.open(str(week_pdf))
            ok("PDF 파일 — 1쪽 가로 A4", doc.page_count == 1 and doc[0].rect.width > doc[0].rect.height,
               f'{doc.page_count}쪽 {round(doc[0].rect.width)}×{round(doc[0].rect.height)}')
            doc.close()
            pngs = render_pdf_png(week_pdf, str(SHOT / "v1310_week_pdf"))
            print(f"   · PDF 렌더 {pngs}")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")
            page.wait_for_timeout(400)

            print("\n[G] 1년 PDF")
            page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
            page.wait_for_timeout(900)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(700)
            yc = page.evaluate(MEASURE_CELL_LINE, '#yearPrint .yw-day[data-date="2026-11-27"] .yw-acc-line')
            ok("1년 PDF — 3칸 한 줄", yc and yc["disp"] in ("grid", "flex") and len(yc["kids"]) == 3
               and yc["w"] > 0 and max(k["over"] for k in yc["kids"]) <= 0
               and yc["h"] <= yc["lh"] * 1.6,
               json.dumps(yc, ensure_ascii=False) if yc else "없음")
            page.evaluate("""() => {
                const el = document.querySelector('#yearPrint .yw-day[data-date="2026-11-27"]');
                if (el) el.scrollIntoView({block: 'center'});
              }""")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "v1310_year_cell.png"))
            page.evaluate("() => { document.body.classList.remove('year-preview'); window.NurungjiTest.clearYearPrint(); }")

            print("\n[H] 옛 기록(총액만) — 한 칸으로 넓게")
            page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-28")
            page.wait_for_timeout(600)
            page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
            page.wait_for_timeout(800)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.wait_for_timeout(600)
            oc = page.evaluate(MEASURE_CELL_LINE, '#yearPrint .yw-day[data-date="2026-11-28"] .yw-acc-line')
            ok("옛 기록은 총액 한 칸 (one)", oc and "one" in (oc["cls"] or "") and len(oc["kids"]) == 1
               and oc["w"] > 0, json.dumps(oc, ensure_ascii=False) if oc else "없음")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")

            print("\n[I] 일간 화면 PDF — 인쇄에서도 글자가 보이는지")
            page2 = browser.new_page(viewport={"width": 412, "height": 900}, device_scale_factor=2)
            page2.on("pageerror", lambda e: errs.append(str(e)))
            page2.add_init_script(FIXED_DATE)
            page2.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page2.evaluate(SEED)
            page2.reload(wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page2.wait_for_timeout(500)
            page2.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-27")
            page2.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
            page2.wait_for_timeout(800)
            page2.emulate_media(media="print")
            page2.wait_for_timeout(300)
            pr = page2.evaluate("""() => {
                const v = document.querySelector('#accStrip .acc-cell.dark .acc-v');
                const cs = getComputedStyle(v);
                return { color: cs.color, bg: getComputedStyle(v.parentElement).backgroundColor, t: v.textContent };
              }""")
            ok("인쇄 — ISA 칸 수치가 밝은 바탕에 짙은 글자", pr["color"] in ("rgb(46, 56, 53)",)
               and pr["t"] == "90,030,110원", json.dumps(pr, ensure_ascii=False))
            day_pdf = SHOT / "v1310_day_screen.pdf"
            page2.pdf(path=str(day_pdf), format="A4", print_background=False)
            page2.emulate_media(media=None)
            pngs = render_pdf_png(day_pdf, str(SHOT / "v1310_day_pdf"))
            print(f"   · 일간 PDF 렌더 {pngs[0]}")
            page2.close()

            ok("자바스크립트 오류 없음", not errs, " / ".join(errs[:3]))
            browser.close()
    finally:
        httpd.shutdown()

    print("\n" + "=" * 60)
    passed = sum(1 for _, c, _ in checks if c)
    print(f"  점검 {passed}/{len(checks)} 통과")
    if fails:
        print("  실패: " + ", ".join(fails))
    print(f"  스크린샷·PDF: {SHOT}/v1310_*")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
