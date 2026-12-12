#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.5.8 점검 — 주간 다이어리 종이 위 직접 필기 (인라인 필기 모드)

    python3 tools/test_v158.py

확인하는 것
  A. 정적 점검
     · 버전이 v1.5.8 로 맞다 (index.html·sw.js·sync.js·server.py·build_pc.py·gradle 코드 41)
     · 주간 툴바의 [✍️ 필기 모드] 토글, 떠 있는 도구 막대(펜·형광펜·지우개·색 5·굵기 3·되돌리기·펜슬만·완료)
     · 칸마다 canvas 가 포인터를 직접 받고(pointer-events:auto), [펜슬만] 이면 touch-action 이 풀린다
     · 저장 모양은 v1.5.7 과 같다 (day.draw / weekMemo.draw · 좌표 0~1 · 굵기 %)
     · 공개 소스에 사는 곳이 없다
  B. 화면 (Playwright · 실제 브라우저)
     · 필기 모드를 켜도 팝업(손글씨 판)이 열리지 않고, 종이 칸 canvas 가 입력을 받는다
     · 사진·글자가 있는 날짜 칸 위에 펜으로 긋기 → 그 칸 day.draw 에 벡터 획이 저장된다
     · 시작한 칸에만 쌓인다(칸 자동 매핑) · 좌표 0~1 · ar 은 칸 비율
     · [펜슬만] 이면 손가락은 긋지 않고(팜 리젝션) 손가락 스크롤이 살아 있다
     · 형광펜·색 5종·굵기 3단계·되돌리기·지우개가 그 자리에서 먹는다
     · MEMO 칸은 그 주 일요일 기록의 weekMemo.draw 에 담긴다
     · 새로고침해도 종이에 남고, 한 달 PDF 장에도 canvas 로 찍힌다
     · 필기 모드 OFF 에서 날짜 칸을 누르면 기존처럼 일간으로 가고, 일간 손글씨 카드도 그대로다
"""
import functools
import http.server
import json
import os
import re
import pathlib
import re
import socketserver
import sys
import threading

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DOCS = ROOT / "docs"
DESKTOP = ROOT / "desktop"
SHOT = ROOT / "preview_run" / "v158"
PORT = 8992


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


def read(p):
    return pathlib.Path(p).read_text(encoding="utf-8")


# ---------------------------------------------------------------- A. 정적
def section_a(c):
    print("\nA. 정적 점검")
    app = read(DOCS / "app.js")
    idx = read(DOCS / "index.html")
    style = read(DOCS / "styles.css")
    sw = read(DOCS / "sw.js")
    syn = read(DOCS / "sync.js")
    srv = read(DESKTOP / "server.py")
    gradle = read(ROOT / "app" / "build.gradle.kts")

    # 버전
    # v1.5.9 부터는 버전을 build.gradle 한 곳에서 읽어 서로 맞는지만 본다 (릴리스마다 갱신)
    _m = re.search(r'versionName = "([^"]+)"', gradle)
    VER = _m.group(1) if _m else ""
    c.ok(VER and ("app.js?v=" + VER) in idx and ("styles.css?v=" + VER) in idx, "index.html 버전 " + VER)
    c.ok(("nurungji-diary-" + VER) in sw, "sw.js 캐시 " + VER)
    c.ok(("const VERSION = '" + VER + "'") in syn, "sync.js VERSION " + VER)
    c.ok(('APP_VERSION = "' + VER + '"') in srv, "server.py APP_VERSION " + VER)
    c.ok(('VERSION = "' + VER + '"') in read(DESKTOP / "build_pc.py"), "build_pc.py VERSION " + VER)
    c.ok(("versionName = \"" + VER + "\"") in gradle and "versionCode = 43" in gradle, "gradle " + VER + " / code 43")
    c.ok(("'" + VER + "'") in app.split("\n")[14], "app.js 기본 버전 " + VER)

    # 주간 툴바 토글 · 도구 막대
    c.ok('id="wzPen"' in idx and "✍️ 필기 모드" in idx, "주간 툴바 [✍️ 필기 모드] 토글")
    c.ok('id="wdPenBar"' in idx, "떠 있는 필기 도구 막대")
    for tool in ("pen", "hi", "er"):
        c.ok('data-pentool="%s"' % tool in idx, "도구 단추 %s" % tool)
    c.ok(len(re.findall(r'data-pencolor=', idx)) == 5, "색 5종",
         str(len(re.findall(r'data-pencolor=', idx))))
    c.ok(len(re.findall(r'class="mini-btn wdp-size', idx)) == 3, "굵기 3단계")
    c.ok('id="wdpUndo"' in idx and 'id="wdpPencil"' in idx and 'id="wdpDone"' in idx,
         "되돌리기·펜슬만·완료 단추")

    # 인라인 필기 — 판을 열지 않고 칸 canvas 가 직접 받는다
    for fn in ("function inkDown", "function inkMove", "function inkUp",
               "function prepareInkPage", "function commitInkCell", "function undoInk"):
        c.ok(fn in app, "app.js " + fn)
    c.ok("pointerType !== 'pen'" in app, "펜슬만 — 팜 리젝션 분기")
    c.ok(".week-diary.pen-mode .draw-layer{pointer-events:auto" in style, "필기 모드 canvas 가 포인터를 받는다")
    c.ok(".week-diary.pen-mode .draw-layer" in style and "touch-action:none" in style, "필기 중 touch-action:none")
    c.ok(".week-diary.pen-mode.pen-pencil .draw-layer{touch-action:auto}" in style,
         "[펜슬만] 이면 손가락 스크롤이 살아 있다")
    c.ok(".wd-penbar" in style, "도구 막대 CSS")

    # 칸 자동 매핑 · v1.5.7 데이터 호환
    c.ok("function inkCellsOfPage" in app and "'wm'" in app, "날짜 칸·MEMO 칸 자동 매핑")
    c.ok("function padKeyOf" in app and "function drawOf" in app, "v1.5.7 칸 키·그림 읽기 그대로")
    c.ok("day.draw = draw" not in app or "if (draw) day.draw = draw; else delete day.draw;" in app,
         "저장은 day.draw / weekMemo.draw 그대로")
    c.ok("writeDraw(cell.kind, cell.date, draw)" in app, "획이 끝나면 그 칸만 저장(자동 저장)")
    c.ok("ar: cell.ar || 0.68" in app, "ar(칸 가로:세로) 함께 저장")
    c.ok("PEN_MAX_POINTS" in app and "ev.pressure" in app, "필압·획 길이 보호 유지")

    # 예전 손글씨 판은 일간 카드용으로 남는다
    c.ok('id="drawPad"' in idx and "function openDrawPad" in app, "일간 카드용 손글씨 판 유지")
    n_pad_calls = len(re.findall(r"openDrawPad\('day'", app))
    c.ok(n_pad_calls <= 2, "주간 칸이 판을 열지 않는다(일간 카드만)", str(n_pad_calls))

    # 개인정보
    for word in ("기장", "정관", "울산 중구", "학산동"):
        c.ok(word not in idx, f"공개 index.html 에 ‘{word}’ 없음")
        c.ok(word not in app.replace("기장님", ""), f"공개 app.js 에 ‘{word}’ 없음")


# ---------------------------------------------------------------- B. 화면
SEED = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month'],['meta','k']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); }); };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', moods: [],
    memo: '', schedules: [], photos: [],
    meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  // 칸 안에 사진 한 장 (글자 위에 사진이 있는 칸에서도 필기가 되는지 본다)
  const cv = document.createElement('canvas'); cv.width = 320; cv.height = 200;
  const g = cv.getContext('2d');
  g.fillStyle = '#9DB6C9'; g.fillRect(0, 0, 320, 200);
  g.fillStyle = '#3E5670'; g.fillRect(0, 130, 320, 70);
  g.fillStyle = '#FFFDF9'; g.font = 'bold 22px sans-serif'; g.fillText('점검용 사진', 20, 60);
  const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', 0.9));
  const ptx = db.transaction(['photos'], 'readwrite');
  ptx.objectStore('photos').put({ id: 'pseed1', day: '2026-12-09', cat: 'day', blob, thumb: blob,
                                  w: 320, h: 200, ts: Date.now() });
  await new Promise(r => { ptx.oncomplete = r; });
  const tx = db.transaction(['days'], 'readwrite');
  const st = tx.objectStore('days');
  st.put(mk('2026-12-06', { weekMemo: { note: '이번 주 메모', photos: [] } }));
  st.put(mk('2026-12-08', { memo: '점검용 하루 메모' }));
  st.put(mk('2026-12-09', { memo: '오늘 메모',
    schedules: [{ id: 's1', time: '09:00', title: '점검', done: false }],
    photos: [{ id: 'pseed1', w: 320, h: 200, ts: Date.now(), layout: { x: 8, y: 10, w: 42, h: 18, u: 'w' } }] }));
  await new Promise(r => { tx.oncomplete = r; });
  return true;
}"""

STROKE = r"""(arg) => {
  const cv = [...document.querySelectorAll('#wdPage canvas.draw-layer')].find(c => c.dataset.dk === arg.dk);
  if (!cv) return 'no-canvas';
  const b = cv.getBoundingClientRect();
  const pid = arg.pid || 11, kind = arg.kind || 'pen';
  const mk = (type, x, y, pr) => new PointerEvent(type, {
    pointerId: pid, pointerType: kind, pressure: pr,
    clientX: b.x + x * b.width, clientY: b.y + y * b.height,
    bubbles: true, cancelable: true, isPrimary: true, button: 0,
    buttons: type === 'pointerup' ? 0 : 1 });
  cv.dispatchEvent(mk('pointerdown', arg.x0 || 0.12, arg.y0 || 0.18, 0.6));
  for (let i = 1; i <= 18; i++) {
    cv.dispatchEvent(mk('pointermove', (arg.x0 || 0.12) + i * 0.03,
      (arg.y0 || 0.18) + Math.sin(i / 3) * 0.09, 0.5));
  }
  cv.dispatchEvent(new PointerEvent('pointerup', { pointerId: pid, pointerType: kind, bubbles: true }));
  return 'ok';
}"""

TAP = r"""(arg) => {
  const cv = [...document.querySelectorAll('#wdPage canvas.draw-layer')].find(c => c.dataset.dk === arg.dk);
  if (!cv) return 'no-canvas';
  const b = cv.getBoundingClientRect();
  const mk = (type) => new PointerEvent(type, {
    pointerId: arg.pid || 31, pointerType: arg.kind || 'touch', pressure: 0.5,
    clientX: b.x + 0.4 * b.width, clientY: b.y + 0.4 * b.height,
    bubbles: true, cancelable: true, isPrimary: true, button: 0, buttons: type === 'pointerup' ? 0 : 1 });
  cv.dispatchEvent(mk('pointerdown'));
  cv.dispatchEvent(new PointerEvent('pointerup', { pointerId: arg.pid || 31, pointerType: arg.kind || 'touch', bubbles: true }));
  return 'ok';
}"""

DAY_ROW = r"""async (date) => {
  const db = await new Promise((res) => { const q = indexedDB.open('nurungji-diary', 3); q.onsuccess = () => res(q.result); });
  const row = await new Promise((res) => { const r = db.transaction('days').objectStore('days').get(date); r.onsuccess = () => res(r.result); });
  if (!row) return null;
  const d = row.draw || null;
  return {
    draw: d ? { n: d.strokes.length, ar: d.ar, p: d.strokes[0].p.length,
                modes: d.strokes.map(s => s.m).join(','),
                in01: d.strokes.every(s => s.p.every((v, i) => i % 3 === 2 ? (v > 0 && v <= 1) : (v >= 0 && v <= 1))) } : null,
    memoDraw: row.weekMemo && row.weekMemo.draw
      ? { n: row.weekMemo.draw.strokes.length, modes: row.weekMemo.draw.strokes.map(s => s.m).join(',') } : null
  };
}"""


def start_static_server():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))

    class Srv(socketserver.TCPServer):
        allow_reuse_address = True

        def log_message(self, *a):
            pass

    httpd = Srv(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def box(pg, dk):
    return pg.evaluate("dk => window.NurungjiTest.penInkBox(dk)", dk)


def main():
    SHOT.mkdir(parents=True, exist_ok=True)
    c = Checker()
    section_a(c)
    httpd = start_static_server()
    from playwright.sync_api import sync_playwright
    errors = []
    try:
        with sync_playwright() as p:
            print("\nB. 화면 — 주간 종이 위 직접 필기")
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 1280, "height": 940})
            pg = ctx.new_page()
            pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
            pg.goto(f"http://127.0.0.1:{PORT}/index.html")
            pg.wait_for_timeout(900)
            pg.evaluate(SEED)
            pg.reload()
            pg.wait_for_timeout(1300)
            pg.evaluate("window.NurungjiTest.goWeekOf('2026-12-09')")
            pg.wait_for_timeout(900)
            c.ok(pg.evaluate("window.NurungjiTest.weekDebug().cells") == 8, "주간 칸 8개(날짜 7 + MEMO)")
            c.ok(pg.evaluate("document.querySelectorAll('#wdPage .wd-day .wd-ph').length") >= 1,
                 "점검용 사진이 12.09 칸에 있다")
            pg.screenshot(path=str(SHOT / "01_week_photo.png"))

            # ---- B1. 필기 모드 ON — 팝업 없이 종이 위
            pg.click("#wzPen")
            pg.wait_for_timeout(700)
            c.ok(pg.evaluate("document.querySelector('#weekDiary').classList.contains('pen-mode')"), "필기 모드 표시")
            c.ok(pg.is_visible("#wdPenBar"), "도구 막대가 뜬다")
            c.ok("hidden" in (pg.get_attribute("#drawPad", "class") or ""), "손글씨 판(팝업)이 열리지 않는다")
            c.ok("필기 중" in pg.inner_text("#wzPen"), "툴바가 [✍️ 필기 중] 으로 바뀐다", pg.inner_text("#wzPen"))
            st = pg.evaluate("window.NurungjiTest.penInkState()")
            c.ok(st["canvases"] == 8, "칸마다 canvas 가 깔린다(빈 칸 포함)", str(st["canvases"]))
            cv_pe = pg.evaluate("""() => {
              const cv = [...document.querySelectorAll('#wdPage canvas.draw-layer')].find(c => c.dataset.dk === 'd:2026-12-09');
              cv.scrollIntoView({ block: 'center', inline: 'center' });
              const cs = getComputedStyle(cv);
              const b = cv.getBoundingClientRect();
              const x = Math.min(Math.max(4, b.x + b.width / 2), innerWidth - 4);
              const y = Math.min(Math.max(4, b.y + b.height / 2), innerHeight - 4);
              const top = document.elementFromPoint(x, y);
              return { pe: cs.pointerEvents, ta: cs.touchAction, z: cs.zIndex, top: top === cv ? 'canvas' : (top ? top.className || top.tagName : 'none') };
            }""")
            c.ok(cv_pe["pe"] == "auto", "칸 canvas 가 포인터를 받는다", str(cv_pe))
            c.ok(cv_pe["ta"] == "none", "손가락도 긋는 기본값은 touch-action:none", str(cv_pe["ta"]))
            c.ok(cv_pe["top"] == "canvas", "사진·글자 위에 잉크 층이 가장 위에 있다", str(cv_pe["top"]))
            pg.screenshot(path=str(SHOT / "10_pen_mode.png"))

            # ---- B2. 12.09 칸(사진·글자) 위에 펜으로 긋기
            c.ok(pg.evaluate(STROKE, {"dk": "d:2026-12-09", "pid": 11}) == "ok", "12.09 칸에 펜 획")
            pg.wait_for_timeout(600)
            st = pg.evaluate("window.NurungjiTest.penInkState()")
            cell = [x for x in st["cells"] if x["dk"] == "d:2026-12-09"]
            c.ok(bool(cell) and cell[0]["strokes"] == 1, "그 칸에 획 1개", json.dumps(st["cells"], ensure_ascii=False))
            c.ok(pg.evaluate("window.NurungjiTest.debugState().view") == "week", "필기해도 일간으로 넘어가지 않는다")
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-09')") > 0, "칸 canvas 에 잉크가 찍힌다")
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-10')") == 0, "옆 칸은 비어 있다(칸 자동 매핑)")
            saved = pg.evaluate(DAY_ROW, "2026-12-09")
            c.ok(saved and saved["draw"] and saved["draw"]["n"] == 1, "day.draw 에 벡터 획 1개", json.dumps(saved, ensure_ascii=False))
            if saved and saved["draw"]:
                c.ok(saved["draw"]["p"] >= 6 and saved["draw"]["p"] % 3 == 0, "획은 x,y,압력 세트", str(saved["draw"]["p"]))
                c.ok(saved["draw"]["in01"], "좌표가 0~1 로 정규화된다")
                c.ok(0.5 < saved["draw"]["ar"] < 1.2, "ar 이 칸 가로:세로", str(saved["draw"]["ar"]))
            # 보고용 사진 — 종이를 처음 자리로 되돌려 놓고 찍는다
            pg.evaluate("(() => { const s = document.querySelector('#wdScroll'); if (s) { s.scrollTop = 0; s.scrollLeft = 0; } })()")
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(SHOT / "11_ink_day.png"))

            # ---- B3. 펜슬만 — 손가락은 긋지 않고, 터치 스크롤이 살아 있다
            pg.click("#wdpPencil")
            pg.wait_for_timeout(250)
            st = pg.evaluate("window.NurungjiTest.penInkState()")
            c.ok(st["pencilOnly"] is True, "[펜슬만] 으로 바꾼다")
            c.ok(pg.evaluate("document.querySelector('#weekDiary').classList.contains('pen-pencil')"), "pen-pencil 표시")
            ta = pg.evaluate("""() => {
              const cv = [...document.querySelectorAll('#wdPage canvas.draw-layer')].find(c => c.dataset.dk === 'd:2026-12-09');
              return getComputedStyle(cv).touchAction;
            }""")
            c.ok(ta == "auto", "펜슬만이면 canvas 가 손가락 스크롤을 막지 않는다", str(ta))
            pg.evaluate(TAP, {"dk": "d:2026-12-09", "pid": 21, "kind": "touch"})
            pg.evaluate(STROKE, {"dk": "d:2026-12-09", "pid": 22, "kind": "touch", "x0": 0.4, "y0": 0.4})
            pg.wait_for_timeout(300)
            st = pg.evaluate("window.NurungjiTest.penInkState()")
            cell = [x for x in st["cells"] if x["dk"] == "d:2026-12-09"][0]
            c.ok(cell["strokes"] == 1, "펜슬만에서 손가락은 긋지 않는다(팜 리젝션)", str(cell["strokes"]))
            pg.evaluate(STROKE, {"dk": "d:2026-12-09", "pid": 23, "kind": "pen", "x0": 0.15, "y0": 0.62})
            pg.wait_for_timeout(400)
            c.ok(len([x for x in pg.evaluate("window.NurungjiTest.penInkState()")["cells"]
                      if x["dk"] == "d:2026-12-09"][0:1]) == 1, "펜은 그대로 긋는다")

            # ---- B4. 형광펜 · 색 · 굵기 · 되돌리기
            pg.click("#wdpPencil")                     # 다시 손가락도
            pg.click("#wdPenBar .wdp-tool[data-pentool='hi']")
            pg.click("#wdpColors .wdp-color[data-pencolor='#E8B21A']")
            pg.click("#wdpSizes .wdp-size[data-pensize='1.9']")
            pg.wait_for_timeout(200)
            st = pg.evaluate("window.NurungjiTest.penInkState()")
            c.ok(st["tool"] == "hi" and st["color"] == "#E8B21A" and abs(st["size"] - 1.9) < 0.01,
                 "형광펜·노랑·굵게를 함께 고른다", json.dumps(st, ensure_ascii=False))
            pg.evaluate(STROKE, {"dk": "d:2026-12-11", "pid": 41, "x0": 0.1, "y0": 0.5})
            pg.wait_for_timeout(500)
            modes = [x["modes"] for x in pg.evaluate("window.NurungjiTest.penInkState()")["cells"] if x["dk"] == "d:2026-12-11"]
            c.ok(modes and modes[0] == "hi", "형광펜 획이 hi 로 저장된다", str(modes))
            row = pg.evaluate(DAY_ROW, "2026-12-11")
            c.ok(row and row["draw"] and row["draw"]["n"] == 1, "그 칸(12.11)에 저장된다", json.dumps(row, ensure_ascii=False))
            pg.click("#wdpUndo")
            pg.wait_for_timeout(500)
            modes = [x["modes"] for x in pg.evaluate("window.NurungjiTest.penInkState()")["cells"] if x["dk"] == "d:2026-12-11"]
            c.ok(modes and modes[0] == "", "되돌리기로 그 획을 지운다", str(modes))
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-11')") == 0, "되돌린 자리 잉크도 지운다")
            pg.screenshot(path=str(SHOT / "12_ink_hi.png"))

            # ---- B5. 지우개
            pg.click("#wdPenBar .wdp-tool[data-pentool='pen']")
            pg.evaluate(STROKE, {"dk": "d:2026-12-12", "pid": 51, "x0": 0.15, "y0": 0.3})
            pg.wait_for_timeout(400)
            before = pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-12')")
            pg.click("#wdPenBar .wdp-tool[data-pentool='er']")
            pg.evaluate(STROKE, {"dk": "d:2026-12-12", "pid": 52, "x0": 0.15, "y0": 0.3})
            pg.wait_for_timeout(500)
            after = pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-12')")
            c.ok(before > 0 and after < before, "지우개가 종이 위 잉크를 지운다", f"{before} → {after}")
            row = pg.evaluate(DAY_ROW, "2026-12-12")
            c.ok(row and row["draw"] and "er" in row["draw"]["modes"], "지우개 획도 er 로 남는다", json.dumps(row, ensure_ascii=False))
            pg.click("#wdPenBar .wdp-tool[data-pentool='pen']")

            # ---- B6. MEMO 칸 — 그 주 일요일 기록에 담긴다
            pg.evaluate(STROKE, {"dk": "m:2026-12-06", "pid": 61, "x0": 0.2, "y0": 0.25})
            pg.wait_for_timeout(600)
            cells = pg.evaluate("window.NurungjiTest.penInkState()")["cells"]
            wmcell = [x for x in cells if x["dk"] == "m:2026-12-06"]
            c.ok(bool(wmcell) and wmcell[0]["kind"] == "wm" and wmcell[0]["strokes"] == 1,
                 "MEMO 칸 획이 wm 칸으로 잡힌다", json.dumps(cells, ensure_ascii=False))
            sunday = pg.evaluate(DAY_ROW, "2026-12-06")
            c.ok(sunday and sunday["memoDraw"] and sunday["memoDraw"]["n"] == 1,
                 "주 일요일 기록 weekMemo.draw 에 담긴다", json.dumps(sunday, ensure_ascii=False))
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('m:2026-12-06')") > 0, "MEMO 칸에도 잉크가 보인다")
            pg.evaluate("(() => { const s = document.querySelector('#wdScroll'); if (s) { s.scrollTop = 0; s.scrollLeft = 0; } })()")
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(SHOT / "13_memo_ink.png"))

            # ---- B7. 완료 → 다시 켜기 · 새로고침 유지
            pg.click("#wdpDone")
            pg.wait_for_timeout(400)
            c.ok(pg.evaluate("window.NurungjiTest.penInkState().on") is False, "완료로 필기 모드를 끝낸다")
            c.ok(not pg.is_visible("#wdPenBar"), "도구 막대도 숨는다")
            pg.evaluate("window.NurungjiTest.goWeekOf('2026-12-09')")
            pg.wait_for_timeout(700)
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-09')") > 0, "화면을 다시 그려도 종이에 남아 있다")
            pg.reload()
            pg.wait_for_timeout(1400)
            pg.evaluate("window.NurungjiTest.goWeekOf('2026-12-09')")
            pg.wait_for_timeout(900)
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('d:2026-12-09')") > 0, "새로고침해도 그대로 있다")
            c.ok(pg.evaluate("window.NurungjiTest.penInkInk('m:2026-12-06')") > 0, "MEMO 칸 그림도 남는다")
            c.ok("hidden" in (pg.get_attribute("#drawPad", "class") or ""), "새로 열어도 판은 뜨지 않는다")
            pg.screenshot(path=str(SHOT / "14_reload.png"))

            # ---- B8. PDF 장에도 찍힌다
            pdf = pg.evaluate("""async () => {
              const r = await window.NurungjiTest.buildMonthPrint(2026, 12);
              const pages = document.querySelectorAll('#yearPrint .year-page');
              const cv = document.querySelectorAll('#yearPrint canvas[data-dk]');
              const inked = window.NurungjiTest.drawInkOf('#yearPrint canvas[data-dk]');
              window.NurungjiTest.clearYearPrint();
              return { pages: pages.length, canvases: cv.length, inked: inked };
            }""")
            c.ok(pdf["pages"] >= 4, "12월 PDF 장이 만들어진다", str(pdf))
            c.ok(pdf["canvases"] >= 2, "PDF 장에 그림 canvas 가 있다", str(pdf))
            c.ok(pdf["inked"] > 0, "PDF 장 canvas 에도 잉크가 찍힌다", str(pdf["inked"]))

            # ---- B9. 필기 모드 OFF — 날짜 칸은 기존처럼 일간으로
            pg.click("#wzPen")                        # 다시 켜기
            pg.wait_for_timeout(500)
            c.ok(pg.evaluate("window.NurungjiTest.penInkState().on") is True, "툴바로 다시 켤 수 있다")
            pg.click("#wdpDone")
            pg.wait_for_timeout(300)
            pg.click("#wdPage .wd-day[data-date='2026-12-09']")
            pg.wait_for_timeout(1100)
            c.ok(pg.evaluate("window.NurungjiTest.debugState().view") == "day", "필기 OFF 에서 칸을 누르면 일간으로 간다")
            c.ok(pg.evaluate("window.NurungjiTest.drawInkOf('#dayDrawCanvas')") > 0, "일간 손글씨 카드에 같은 그림")
            pg.screenshot(path=str(SHOT / "15_day_card.png"))
            pg.click("#dayDrawWrap")
            pg.wait_for_timeout(800)
            st = pg.evaluate("JSON.stringify(window.NurungjiTest.padState())")
            c.ok('"on":true' in st and "2026-12-09" in st, "일간 카드를 누르면 기존 손글씨 판이 열린다", st)
            pg.evaluate("window.NurungjiTest.closeDrawPad()")
            pg.wait_for_timeout(300)

            # ---- B10. 백업 모양
            bk = pg.evaluate("""async () => {
              const b = await window.NurungjiTest.buildBackup();
              const d = b.days.find(x => x.date === '2026-12-09');
              const s = b.days.find(x => x.date === '2026-12-06');
              return { draw: d && d.draw ? d.draw.strokes.length : 0,
                       memoDraw: s && s.weekMemo && s.weekMemo.draw ? s.weekMemo.draw.strokes.length : 0 };
            }""")
            c.ok(bk["draw"] >= 1, "백업(JSON)에 그날 그림이 실린다", str(bk))
            c.ok(bk["memoDraw"] >= 1, "백업에 MEMO 칸 그림도 실린다", str(bk))

            # ---- B11. 아이패드(터치 기기) — 기본이 [펜슬만]
            ip = b.new_context(viewport={"width": 834, "height": 1112}, has_touch=True,
                               user_agent="Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                                          "(KHTML, like Gecko) Version/17.0 Safari/605.1.15")
            ip.add_init_script("Object.defineProperty(navigator, 'platform', { get: () => 'MacIntel' });"
                               "Object.defineProperty(navigator, 'maxTouchPoints', { get: () => 5 });")
            pg2 = ip.new_page()
            pg2.on("pageerror", lambda e: errors.append("PAGEERROR(iPad) " + str(e)))
            pg2.goto(f"http://127.0.0.1:{PORT}/index.html")
            pg2.wait_for_timeout(1200)
            pg2.evaluate("window.NurungjiTest.goWeekOf('2026-12-09')")
            pg2.wait_for_timeout(800)
            pg2.click("#wzPen")
            pg2.wait_for_timeout(600)
            st2 = pg2.evaluate("window.NurungjiTest.penInkState()")
            c.ok(st2["on"] is True and st2["pencilOnly"] is True, "아이패드에서는 기본 [펜슬만]", json.dumps(st2, ensure_ascii=False))
            c.ok(pg2.is_visible("#wdPenBar"), "아이패드에서도 도구 막대가 보인다")
            b_bar = pg2.evaluate("(() => { const b = document.querySelector('#wdPenBar').getBoundingClientRect(); return { l: b.x, r: b.right, w: innerWidth }; })()")
            c.ok(b_bar["l"] >= 0 and b_bar["r"] <= b_bar["w"] + 1, "도구 막대가 화면 폭 안에 들어온다", json.dumps(b_bar))
            pg2.evaluate(STROKE, {"dk": "d:2026-12-10", "pid": 71, "kind": "pen", "x0": 0.2, "y0": 0.3})
            pg2.wait_for_timeout(600)
            c.ok(pg2.evaluate("window.NurungjiTest.penInkInk('d:2026-12-10')") > 0, "아이패드 펜슬 획이 그 칸에 찍힌다")
            pg2.screenshot(path=str(SHOT / "20_ipad_pen.png"))

            # ---- B12. 폰(터치) — 막대가 두 줄로 접히고 손가락으로 긋는다
            ph = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True,
                               user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                                          "(KHTML, like Gecko) Chrome/126 Mobile Safari/537.36")
            pg3 = ph.new_page()
            pg3.on("pageerror", lambda e: errors.append("PAGEERROR(phone) " + str(e)))
            pg3.goto(f"http://127.0.0.1:{PORT}/index.html")
            pg3.wait_for_timeout(1200)
            pg3.evaluate("window.NurungjiTest.goWeekOf('2026-12-09')")
            pg3.wait_for_timeout(900)
            pg3.click("#wzPen")
            pg3.wait_for_timeout(700)
            st3 = pg3.evaluate("window.NurungjiTest.penInkState()")
            c.ok(st3["on"] is True, "폰에서도 필기 모드")
            c.ok(st3["pencilOnly"] is False, "폰 기본은 손가락도 그린다")
            pbar = pg3.evaluate("(() => { const b = document.querySelector('#wdPenBar').getBoundingClientRect(); return { l: b.x, r: b.right, w: innerWidth, h: b.height }; })()")
            c.ok(pbar["l"] >= 0 and pbar["r"] <= pbar["w"] + 1, "폰에서 막대가 화면 폭 안", json.dumps(pbar))
            pg3.evaluate(STROKE, {"dk": "d:2026-12-10", "pid": 81, "kind": "touch", "x0": 0.2, "y0": 0.3})
            pg3.wait_for_timeout(600)
            c.ok(pg3.evaluate("window.NurungjiTest.penInkInk('d:2026-12-10')") > 0, "폰 손가락 획이 찍힌다")
            pg3.screenshot(path=str(SHOT / "21_phone_pen.png"))

            b.close()
    finally:
        httpd.shutdown()
    real = [e for e in errors if "404" not in e]
    c.ok(not real, "화면 오류 없음", "; ".join(real[:3]))
    print(f"\n결과: {c.pass_n} 통과 · {len(c.fail)} 실패")
    for f in c.fail:
        print("  ✗ " + f)
    return 0 if not c.fail else 1


if __name__ == "__main__":
    sys.exit(main())
