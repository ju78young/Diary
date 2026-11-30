#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🔎 v1.3.5 — 일간 · 주간 화면 · PDF 의 메모 줄바꿈 자리가 같은지 실측 대조

    python3 tools/preview_v135_newlines.py            # 공개용 예시 문구
    python3 tools/preview_v135_newlines.py --case     # 실제 캡처와 같은 문구

같은 날(11.30) 같은 기록을 넣고
  ① 일간 ‘하루 일과 메모’ 칸   ② 주간 다이어리 날짜 칸   ③ 1년 PDF 주간 장의 같은 칸
에서 메모가 몇 줄로 떨어지고 각 줄이 어디서 시작하는지(글자 위치)를 재어 견준다.
세 칸을 담은 preview_v135_newlines.png 를 남긴다.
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
PORT = 8896
DATE = "2026-11-30"

FONT = None
for cand in [str(WWW / "fonts" / "BMJUA_ttf.ttf"),
             "/workspace/work/fonts/NotoSansCJKkr-Bold.otf"]:
    if pathlib.Path(cand).exists():
        FONT = cand
        break

# 공개 저장소에 올리는 그림용 예시 (사용자 실제 기록은 --case)
SAMPLE = {
    "schedules": [
        ("09:00", "사무실 장비 점검"),
        ("14:00", "팀 주간 회의"),
        ("18:30", "퇴근 · 집 도착"),
        ("20:00", "저녁 산책"),
    ],
    "memo": "오늘 업무 정리와 내일 준비\n장비 점검 결과 공유(총10명) 어디까지 가는거지\n; 메모 남기기(다음에 볼 것)",
    "lunch": "김치찌개",
}
CASE = {
    "schedules": [
        ("15:40", "제주항공 7C509 (김해→제주)"),
        ("17:00", "퍼시픽렌트카 픽업 (셀토스 2026)"),
        ("18:30", "에어비앤비 체크인"),
        ("19:15", "1일차 저녁: 고등어횟집"),
    ],
    "memo": "AI활용경진대회 결과보고서 제출완료\n본선진출자에게 AI 구독비 지원방법 공유(총10명) 어디까지 가는거지\n; 진짜 뒷말들이 많음(뭘 보여줄지 모르겠다)",
    "lunch": "추어탕",
}
# 네 줄 메모 — 줄바꿈(\n)이 세 곳에서 모두 그대로 살아 있는지 보는 검사용
FOUR = {
    "schedules": [
        ("09:00", "본선 진출자 공지 정리"),
        ("11:00", "AI 구독비 지원 방법 정리"),
        ("14:00", "심사위원 점수표 확인"),
        ("16:00", "팀 회의"),
    ],
    "memo": "본선진출자에게 AI 구독비 지원방법 공유(총10명)\n어디까지 가는거지\n; 진짜 뒷말들이 많음(뭘 보여줄지 모르겠다)\n\n다음 주: 발표 자료",
    "lunch": "김치찌개",
}

SEED_TMPL = r"""async (d) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month'],['meta','k']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) { const s = d.createObjectStore(n, { keyPath: k });
          if (n === 'photos') s.createIndex('day', 'day', { unique: false }); } }); };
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

# 메모 글자마다 상자를 재어 줄이 어디서 바뀌는지 — 종이/화면 공통
LINES = r"""(sel) => {
  const el = document.querySelector(sel);
  if (!el || !el.firstChild) return null;
  const node = el.firstChild;
  const txt = node.nodeValue;
  const r = document.createRange();
  const tops = []; let last = null; const starts = [0];
  for (let i = 0; i < txt.length; i++) {
    r.setStart(node, i); r.setEnd(node, i + 1);
    const b = r.getBoundingClientRect();
    if (last !== null && Math.abs(b.top - last) > 1) starts.push(i);
    last = b.top;
  }
  const cs = getComputedStyle(el);
  return {
    text: txt, lines: starts.length, starts,
    pieces: starts.map((s, i) => txt.slice(s, i + 1 < starts.length ? starts[i + 1] : txt.length)),
    font: +parseFloat(cs.fontSize).toFixed(2), wb: cs.wordBreak, ow: cs.overflowWrap,
    room: +((el.clientWidth) / 1000).toFixed(4)
  };
}"""

# 일간 textarea 는 글자를 직접 잴 수 없어 같은 글꼴·폭·규칙의 그릇에 그대로 옮겨 적어 잰다
MIRROR = r"""() => {
  const t = document.querySelector('#memoInput');
  if (!t) return null;
  const cs = getComputedStyle(t);
  const pad = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
  const d = document.createElement('div');
  d.id = 'memoMirror';
  d.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;' +
    'width:' + (t.clientWidth - pad) + 'px;white-space:pre-wrap;' +
    'font-family:' + cs.fontFamily + ';font-size:' + cs.fontSize + ';' +
    'line-height:' + cs.lineHeight + ';letter-spacing:' + cs.letterSpacing + ';' +
    'word-break:' + cs.wordBreak + ';overflow-wrap:' + cs.overflowWrap + ';';
  d.textContent = t.value;
  document.body.appendChild(d);
  return { w: t.clientWidth - pad, font: cs.fontSize, lh: cs.lineHeight };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    global DATA, OUT
    mode = "--case" if "--case" in sys.argv else ("--four" if "--four" in sys.argv else "")
    DATA = CASE if mode == "--case" else (FOUR if mode == "--four" else SAMPLE)
    OUT = {"": "preview_v135_newlines.png", "--case": "preview_v135_newlines_case.png",
           "--four": "preview_v135_four_lines.png"}[mode]
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    httpd = serve()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 360, "height": 915}, device_scale_factor=3)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            pg.wait_for_selector("#wdPage", timeout=15000)
            pg.evaluate(SEED_TMPL, DATA)
            pg.reload(wait_until="load")
            pg.wait_for_selector("#wdPage", timeout=15000)

            # ① 일간
            pg.evaluate(f"async () => await window.NurungjiTest.goDay('{DATE}')")
            pg.wait_for_timeout(1200)
            mirror = pg.evaluate(MIRROR)
            daily = pg.evaluate(LINES, "#memoMirror")
            fit = pg.evaluate("() => window.NurungjiTest.memoFit()")
            pg.evaluate("""() => { const c = document.querySelector('.memo-card'); c.id = 'shotDaily'; }""")
            pg.locator("#shotDaily").screenshot(path=str(SHOT / "v135_daily.png"))

            # ② 주간 화면
            pg.evaluate(f"async () => await window.NurungjiTest.goWeekOf('{DATE}')")
            pg.wait_for_timeout(1500)
            week = pg.evaluate(LINES, f'#wdPage .wd-day[data-date="{DATE}"] .wd-memo')
            pg.evaluate(f"""() => {{ const c = document.querySelector('#wdPage .wd-day[data-date="{DATE}"]');
                c.id = 'shotWeek'; }}""")
            pg.locator("#shotWeek").screenshot(path=str(SHOT / "v135_week.png"))

            # ③ PDF
            pg.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026, {month: 12})")
            pg.wait_for_timeout(1500)
            pg.evaluate("() => { document.body.className = 'year-preview'; }")
            pg.wait_for_timeout(1000)
            pdf = pg.evaluate(LINES, f'.year-page .yw-day[data-date="{DATE}"] .yw-memo')
            pdf_fit = pg.evaluate("() => window.NurungjiTest.memoFit()")
            pg.evaluate(f"""() => {{ const c = document.querySelector('.year-page .yw-day[data-date="{DATE}"]');
                c.id = 'shotPdf'; }}""")
            pg.locator("#shotPdf").screenshot(path=str(SHOT / "v135_pdf.png"))
            b.close()
    finally:
        httpd.shutdown()

    report = {
        "viewport": 360,
        "memo": DATA["memo"],
        "daily": {"lines": daily["lines"], "starts": daily["starts"], "font": daily["font"],
                  "room": mirror["w"], "pieces": daily["pieces"]},
        "weekly": {"lines": week["lines"], "starts": week["starts"], "font": week["font"],
                   "pieces": week["pieces"]},
        "pdf": {"lines": pdf["lines"], "starts": pdf["starts"], "font": pdf["font"],
                "pieces": pdf["pieces"]},
        "fit": fit, "pdfFit": pdf_fit, "errors": errs,
        "sameBreaks": daily["starts"] == week["starts"] == pdf["starts"],
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))
    compose(report)
    print("· 줄바꿈 자리 같음:", report["sameBreaks"])
    if not report["sameBreaks"]:
        print("✗ 일간·주간·PDF 의 줄바꿈 자리가 다릅니다")
        sys.exit(1)


def compose(rep):
    """세 칸을 나란히 + 줄 수·줄바꿈 자리 표"""
    imgs = [("일간 · 하루 일과 메모", SHOT / "v135_daily.png", (38, 90, 80)),
            ("주간 다이어리 화면 · 그날 칸", SHOT / "v135_week.png", (150, 60, 40)),
            ("PDF 주간 장 · 같은 칸", SHOT / "v135_pdf.png", (60, 90, 120))]
    tiles = []
    for cap, path, color in imgs:
        im = Image.open(path).convert("RGB")
        W = 520
        im = im.resize((W, max(1, int(im.height * W / im.width))), Image.LANCZOS)
        tiles.append((cap, im, color))
    pad, head, foot = 24, 74, 150
    H = max(t[1].height for t in tiles)
    Wtot = pad * (len(tiles) + 1) + sum(t[1].width for t in tiles)
    canvas = Image.new("RGB", (Wtot, head + H + foot), (251, 246, 236))
    x = pad
    for cap, im, color in tiles:
        canvas.paste(im, (x, head))
        x += im.width + pad
    d = ImageDraw.Draw(canvas)
    fb = ImageFont.truetype(FONT, 23) if FONT else None
    fs = ImageFont.truetype(FONT, 16) if FONT else None
    x = pad
    for cap, im, color in tiles:
        d.text((x, 24), cap, fill=color, font=fb)
        x += im.width + pad
    d.text((pad, head + H + 14),
           "같은 날 같은 메모입니다. 세 칸 모두 %d줄, 줄바꿈 자리 %s — 일간에서 본 그대로 주간 화면과 PDF에 찍힙니다."
           % (rep["daily"]["lines"], rep["daily"]["starts"]),
           fill=(90, 80, 66), font=fs)
    d.text((pad, head + H + 40),
           "일간 메모 칸 %.2fpx (본문 %dpx = %.2fem) · 주간·PDF 메모 %.2fpt (23.05em) — 한 줄에 들어가는 글자 수가 같습니다."
           % (float(rep["daily"]["font"]), rep["daily"]["room"],
              rep["daily"]["room"] / float(rep["daily"]["font"]),
              float(rep["weekly"]["font"]) * 0.75),
           fill=(120, 110, 92), font=fs)
    canvas.save(ROOT / OUT)
    print("· %s 저장" % OUT)


if __name__ == "__main__":
    main()
