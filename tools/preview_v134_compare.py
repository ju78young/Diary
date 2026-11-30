#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""📐 v1.3.4 — 주간 화면 ↔ PDF 저장본 비율 비교 미리보기

    python3 tools/preview_v134_compare.py

같은 날(11.30) 같은 기록(일정 4개 + 메모 3줄 + 점심 + 사진 1장)을 넣고
  ① 주간 다이어리 화면의 날짜 칸  ② 1년 PDF 주간 장의 같은 날짜 칸
을 재어 칸 대비 비율(글자 크기·줄 위치·사진 자리)을 견주고,
두 칸을 같은 크기로 나란히 담은 preview_v134_compare.png 를 남긴다.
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

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run"
PORT = 8894
DATE = "2026-11-30"

FONT = None
for cand in [str(WWW / "fonts" / "BMJUA_ttf.ttf"),
             "/workspace/work/fonts/NotoSansCJKkr-Bold.otf"]:
    if pathlib.Path(cand).exists():
        FONT = cand
        break

# 예시 기록 — 공개 저장소에 올리는 비교 그림용 (사용자 실제 기록은 --case)
SAMPLE = {
    "schedules": [
        ("09:00", "사무실 장비 점검"),
        ("14:00", "팀 주간 회의"),
        ("18:30", "퇴근 · 집 도착"),
        ("20:00", "저녁 산책"),
    ],
    "memo": "오늘 업무 정리와 내일 준비\n장비 점검 결과 공유(총10명)\n; 메모 남기기(다음에 볼 것)",
    "lunch": "김치찌개",
}
CASE = {
    "schedules": [
        ("15:40", "제주항공 7C509 (김해→제주)"),
        ("17:00", "퍼시픽렌트카 픽업 (셀토스 2026)"),
        ("18:30", "에어비앤비 체크인"),
        ("19:15", "1일차 저녁: 고등어횟집"),
    ],
    "memo": "AI활용경진대회 결과보고서 제출완료\n본선진출자에게 AI 구독비 지원방법 공유(총10명)\n; 진짜 뒷말들이 많음(뭘 보여줄지 모르겠다)",
    "lunch": "추어탕",
}

SEED_TMPL = r"""async (d) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); }); };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const c = document.createElement('canvas'); c.width = 1440; c.height = 1010;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, 1440, 1010);
  g.fillStyle = '#123a6b'; g.fillRect(0, 0, 1440, 90);
  g.fillStyle = '#dcdcdc'; for (let i = 0; i < 18; i++) g.fillRect(40, 120 + i * 48, 1360, 2);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
  const day = {
    date: '2026-11-30', weather: 'sunny', temp: '', shift: 'vacation', mood: 'calm',
    memo: d.memo,
    schedules: d.schedules.map((s, i) => ({ id: 's' + (i + 1), time: s[0], title: s[1], done: false })),
    photos: [{ id: 'p1', w: 1440, h: 1010, ts: Date.now() }],
    meals: { breakfast: '', lunch: d.lunch, dinner: '', snack: '' },
    meds: { done: true, time: '08:10', note: '' },
    shopping: [],
    account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '7000', updatedAt: Date.now()
  };
  await new Promise(r => { const t = db.transaction(['days', 'photos'], 'readwrite');
    t.objectStore('days').put(day);
    t.objectStore('photos').put({ id: 'p1', day: '2026-11-30', cat: 'day', blob, thumb: blob, w: 1440, h: 1010, ts: Date.now() });
    t.oncomplete = r; });
  db.close(); return true;
}"""

# 칸 하나의 속을 칸 폭·높이 대비 %로 잰다 (화면·PDF 같은 함수)
GEOM = r"""(a) => {
  const P = a.prefix, date = a.date;
  const cell = document.querySelector(a.sel + '[data-date="' + date + '"]');
  if (!cell) return null;
  const c = cell.getBoundingClientRect();
  const rel = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x: +((b.x - c.x) / c.width * 100).toFixed(2), y: +((b.y - c.y) / c.height * 100).toFixed(2),
             w: +(b.width / c.width * 100).toFixed(2), h: +(b.height / c.height * 100).toFixed(2) }; };
  const css = el => { const s = getComputedStyle(el);
    return { fontPct: +(parseFloat(s.fontSize) / c.width * 100).toFixed(3),
             lhPct: +(parseFloat(s.lineHeight) / c.width * 100).toFixed(3), pad: s.padding }; };
  const q = s => cell.querySelector('.' + P + '-' + s);
  const body = q('dbody');
  return {
    cell: { w: +c.width.toFixed(1), h: +c.height.toFixed(1), ratio: +(c.width / c.height).toFixed(4) },
    head: rel(q('dhead')),
    body: Object.assign(rel(body), css(body)),
    area: rel(q('darea')),
    lines: [...q('dinner').children].map(e => ({ cls: e.className, text: e.textContent.slice(0, 20), ...rel(e) })),
    acc: rel(q('acc-line')),
    photos: [...cell.querySelectorAll('.' + P + '-ph')].map(e => rel(e))
  };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    global DATA, OUT
    case = "--case" in sys.argv
    DATA = CASE if case else SAMPLE
    OUT = "preview_v134_compare_case.png" if case else "preview_v134_compare.png"
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    httpd = serve()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 412, "height": 915}, device_scale_factor=3)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            pg.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            pg.evaluate(SEED_TMPL, DATA)
            pg.reload(wait_until="load")
            pg.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            pg.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-30')")
            pg.wait_for_timeout(1500)
            scr = pg.evaluate(GEOM, {"sel": "#wdPage .wd-day", "date": DATE, "prefix": "wd"})
            pg.evaluate("""(d) => { const c = document.querySelector('#wdPage .wd-day[data-date="' + d + '"]');
                c.id = 'shotScreen'; }""", DATE)
            pg.wait_for_timeout(200)
            pg.locator("#shotScreen").screenshot(path=str(SHOT / "v134_screen_cell.png"))

            pg.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026, {month: 12})")
            pg.wait_for_timeout(1500)
            pg.evaluate("() => { document.body.className = 'year-preview'; }")
            pg.wait_for_timeout(1200)
            pdf = pg.evaluate(GEOM, {"sel": ".year-page .yw-day", "date": DATE, "prefix": "yw"})
            pg.evaluate("""(d) => { const c = document.querySelector('.year-page .yw-day[data-date="' + d + '"]');
                c.id = 'shotPdf'; }""", DATE)
            pg.wait_for_timeout(200)
            pg.locator("#shotPdf").screenshot(path=str(SHOT / "v134_pdf_cell.png"))
            b.close()
    finally:
        httpd.shutdown()

    print(json.dumps({"screen": scr, "pdf": pdf, "errors": errs}, ensure_ascii=False, indent=1))
    compose()


def compose():
    """두 칸을 같은 폭으로 키워 나란히 + 비율 표"""
    a = Image.open(SHOT / "v134_screen_cell.png").convert("RGB")
    b = Image.open(SHOT / "v134_pdf_cell.png").convert("RGB")
    W = 760
    a = a.resize((W, int(a.height * W / a.width)), Image.LANCZOS)
    b = b.resize((W, int(b.height * W / b.width)), Image.LANCZOS)
    pad, head, foot = 26, 78, 122
    H = max(a.height, b.height)
    canvas = Image.new("RGB", (pad * 3 + W * 2, head + H + foot), (251, 246, 236))
    canvas.paste(a, (pad, head))
    canvas.paste(b, (pad * 2 + W, head))
    d = ImageDraw.Draw(canvas)
    fb = ImageFont.truetype(FONT, 30) if FONT else None
    fs = ImageFont.truetype(FONT, 19) if FONT else None
    d.text((pad, 24), "주간 다이어리 화면 (v1.3.4)", fill=(38, 90, 80), font=fb)
    d.text((pad * 2 + W, 24), "PDF 저장본의 같은 칸", fill=(150, 60, 40), font=fb)
    d.text((pad, head + H + 14),
           "같은 날(11.30) 같은 기록입니다. 두 칸의 가로:세로가 같고, 글자 크기·줄 위치·사진 자리가 칸 대비 같은 비율입니다.",
           fill=(90, 80, 66), font=fs)
    canvas.save(SHOT / OUT)
    print("· %s 저장" % OUT)


if __name__ == "__main__":
    main()
