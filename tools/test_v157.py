#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.5.7 점검 — ① 날씨 지역 고르기 ② PC 주가(코스피·코스닥) ③ 아이패드 애플 펜슬 손글씨

    python3 tools/test_v157.py

확인하는 것
  A. 정적 점검
     · server.py 에 /api/net 대행이 있고, 허용 주소(네이버 금융·Open-Meteo·위치 역검색)만 받는다
     · app.js 의 PC_PROXY_HOSTS 가 server.py 의 NET_ALLOWED 와 같다
     · 공개 소스에 사는 곳이 박혀 있지 않다 (기본값 서울 · 지역은 설정에 저장)
     · 버전이 v1.5.7 로 맞다 (app.js·index.html·sw.js·sync.js·server.py·build_pc·gradle)
     · 그림은 벡터 획으로 저장되고, 주간 칸·MEMO 칸·PDF 장·동기화·백업에 함께 실린다
  B. PC 서버 대행 (실제 HTTP·실제 서버)
     · /api/net 으로 네이버 일별시세·실시간 지수·Open-Meteo 날씨를 받아 온다
     · 허용 밖 주소·읽기 아닌 요청은 거절한다
  C. PC 화면 (Playwright + server.py)
     · 날씨 지역: 기본 서울 → 검색/빠른 선택으로 부산 저장 → 날씨 가져오기 → 기온·아이콘 채워짐
     · 종합주가지수: [지수 불러오기] 로 코스피·코스닥이 PC 에서도 채워진다 (예전엔 CORS 로 실패)
  D. 손글씨 (Playwright)
     · 펜슬(pointerType='pen') 만 그려지고 손가락(touch)은 팜 리젝션으로 무시된다
     · 형광펜·지우개·색·굵기·되돌리기·전체 지우기가 먹는다
     · 저장 → 그날 기록(day.draw)에 벡터 획이 남고, 주간 칸 canvas 에 잉크가 찍힌다
     · 다시 열어도 남고, 1년 PDF 장에도 canvas 로 찍힌다 · MEMO 칸도 같다
"""
import functools
import http.server
import json
import os
import pathlib
import re
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.request

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DESKTOP = ROOT / "desktop"
SHOT = ROOT / "preview_run" / "v157"
PORT = 8987                      # server.py 가 실제로 쓰는 포트
FIXED_DATE = r"""(() => {
  const OFFSET = new Date('2026-12-09T10:20:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""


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


def current_version():
    """릴리스마다 바뀌는 버전은 build.gradle 한 곳에서 읽는다 (v1.5.9 부터)."""
    m = re.search(r'versionName = "([^"]+)"', read(ROOT / "app" / "build.gradle.kts"))
    return m.group(1) if m else ""


VER = current_version()


# ---------------------------------------------------------------- A. 정적
def section_a(c):
    print("\nA. 정적 점검")
    srv = read(DESKTOP / "server.py")
    app = read(ROOT / "docs" / "app.js")
    idx = read(ROOT / "docs" / "index.html")
    style = read(ROOT / "docs" / "styles.css")
    sw = read(ROOT / "docs" / "sw.js")
    syn = read(ROOT / "docs" / "sync.js")
    gradle = read(ROOT / "app" / "build.gradle.kts")

    c.ok(('APP_VERSION = "' + VER + '"') in srv, "server.py APP_VERSION " + VER)
    c.ok('path == "/api/net"' in srv, "server.py 에 /api/net 경로")
    c.ok("def _net(self)" in srv, "server.py 에 _net 대행 함수")
    for host in ("https://api.finance.naver.com/", "https://polling.finance.naver.com/",
                 "https://api.open-meteo.com/", "https://geocoding-api.open-meteo.com/"):
        c.ok(host in srv, "server.py NET_ALLOWED 에 " + host)
    c.ok('!= "GET"' in srv or '!= "GET":' in srv, "server.py 는 읽기(GET)만 대행")
    proxy_app = re.search(r"const PC_PROXY_HOSTS = \[(.*?)\];", app, re.S)
    proxy_srv = re.search(r"NET_ALLOWED = \((.*?)\)", srv, re.S)
    hosts_app = set(re.findall(r"'(https://[^']+)'", proxy_app.group(1))) if proxy_app else set()
    hosts_srv = set(re.findall(r'"(https://[^"]+)"', proxy_srv.group(1))) if proxy_srv else set()
    c.ok(hosts_app and hosts_app == hosts_srv, "app.js PC_PROXY_HOSTS = server.py NET_ALLOWED",
         f"app={sorted(hosts_app)} srv={sorted(hosts_srv)}")
    c.ok("if (pcProxyFor(url))" in app, "PC 화면은 대행 주소만 서버로 보낸다(구글은 직접)")

    # 날씨 지역
    c.ok("const WEATHER_DEFAULT = { name: '서울'" in app, "날씨 기본값은 서울")
    c.ok("settings.weatherPlace" in app, "지역은 설정(localStorage)에 저장")
    c.ok("geocoding-api.open-meteo.com/v1/search" in app, "지역명 검색은 Open-Meteo Geocoding")
    c.ok("navigator.geolocation" in app, "현재 위치로 잡기")
    c.ok("reverse-geocode-client" in app, "현재 위치 → 동네 이름")
    c.ok("WEATHER_PRESETS" in app and "'제주'" in app, "주요 도시 빠른 선택")
    c.ok("id=\"weatherPlaceModal\"" in idx, "지역 고르기 창이 index.html 에 있다")
    c.ok("id=\"wpPresets\"" in idx and "data-preset=\"부산\"" in idx, "빠른 선택 칩")
    c.ok("id=\"weatherPlaceBtn\"" in idx, "날씨 카드 옆 지역 단추")
    # 사는 곳 하드코딩 금지
    for word in ("기장", "정관", "울산 중구", "학산동"):
        c.ok(word not in idx, f"공개 index.html 에 ‘{word}’ 없음")
        c.ok(word not in app.replace("기장님", ""), f"공개 app.js 에 ‘{word}’ 없음 (그림·날씨 기본값)")

    # 손글씨
    c.ok("pointerType !== 'pen'" in app, "펜슬 외 입력은 팜 리젝션으로 무시")
    c.ok("function padDown" in app and "function padMove" in app, "포인터로 획 긋기")
    c.ok("destination-out" in app, "지우개(투명 지우기)")
    c.ok("PEN_HI_MUL" in app, "형광펜은 반투명·굵게")
    c.ok("ev.pressure" in app or "typeof ev.pressure" in app, "필압으로 굵기 변화")
    c.ok("const penPad = {" in app, "손글씨 판 상태")
    c.ok("drawRecord(d.draw)" in syn, "동기화에 그날 그림을 싣는다")
    c.ok("draw: drawRecord(wm.draw)" in syn or "draw: drawRecord(rec.weekMemo.draw)" in syn,
         "동기화에 MEMO 칸 그림도 싣는다")
    c.ok("drawLayer" in app or "drawCanvasHtml" in app, "칸 위 그림 레이어")
    c.ok(".draw-layer" in style, "그림 레이어 CSS")
    c.ok(".dp-sheet" in style, "손글씨 판 CSS")
    c.ok("id=\"drawPad\"" in idx, "손글씨 판 HTML")
    c.ok("data-tool=\"er\"" in idx and "dp-color" in idx and "dp-size" in idx, "도구·색·굵기 단추")
    c.ok("id=\"dayDrawCanvas\"" in idx, "일간 화면 손글씨 카드")

    # 버전
    c.ok(("app.js?v=" + VER) in idx, "index.html 버전 " + VER)
    c.ok(("nurungji-diary-" + VER) in sw, "sw.js 캐시 " + VER)
    c.ok(("const VERSION = '" + VER + "'") in syn, "sync.js VERSION " + VER)
    c.ok(('VERSION = "' + VER + '"') in read(DESKTOP / "build_pc.py"), "build_pc.py VERSION " + VER)
    c.ok(('versionName = "' + VER + '"') in gradle and "versionCode = 43" in gradle, "gradle " + VER + " / code 43")
    c.ok("include_granted_scopes" not in srv.split("include_granted_scopes 는 넣지 않는다")[0].split('"scope": SCOPE,')[-1][:400],
         "include_granted_scopes 는 실제 요청에 없다 (v1.5.6b 유지)")
    # v1.5.6 수정 유지
    imp = srv.index("\ntry:\n    import updater")
    c.ok(srv.index("sys.path.insert(0, HERE)") < imp, "server.py: sys.path 보강이 import updater 보다 먼저")
    c.ok(srv.index("실행로그.txt") < imp, "server.py: 로그 연결이 import updater 보다 먼저")


# ---------------------------------------------------------------- B. 서버 대행
def start_server():
    tmp = ROOT / "preview_run" / "v157pc"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    shutil.copytree(WWW, tmp / "www")
    for name in ("server.py", "updater.py"):
        shutil.copy2(DESKTOP / name, tmp / name)
    (tmp / "config.json").write_text(json.dumps({"port": PORT, "deviceName": "점검용"}, ensure_ascii=False), encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "server.py", "--no-open"], cwd=str(tmp),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/info", timeout=1) as r:
                json.loads(r.read().decode())
                return proc, tmp
        except Exception:
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError("server.py 가 뜨지 않았습니다")


def post_net(url, method="GET", headers=None):
    body = json.dumps({"url": url, "method": method, "headers": headers or {}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/net", data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Origin", f"http://127.0.0.1:{PORT}")
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode() or "{}")


def section_b(c):
    print("\nB. PC 서버 대행 (/api/net)")
    info = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/info", timeout=5).read().decode())
    c.ok(info.get("version") == VER, "서버가 v" + VER + " 로 답한다", str(info.get("version")))
    r = post_net("https://api.finance.naver.com/siseJson.naver?symbol=KOSPI&requestType=1"
                 "&startTime=20261201&endTime=20261208&timeframe=day", headers={"Accept": "text/plain"})
    c.ok(r.get("status") == 200, "네이버 일별시세 200", str(r)[:160])
    rows = re.findall(r'\["(\d{8})",\s*[\d.]+,\s*[\d.]+,\s*[\d.]+,\s*([\d.]+)', r.get("body") or "")
    c.ok(len(rows) >= 3, "일별시세에 날짜·종가 줄이 있다", str(len(rows)))
    r2 = post_net("https://polling.finance.naver.com/api/realtime/domestic/index/KOSPI,KOSDAQ",
                  headers={"Accept": "application/json"})
    c.ok(r2.get("status") == 200 and '"itemCode":"KOSPI"' in (r2.get("body") or ""),
         "네이버 실시간 지수 200", str(r2)[:120])
    r3 = post_net("https://api.open-meteo.com/v1/forecast?latitude=35.18&longitude=129.08"
                  "&daily=weathercode,temperature_2m_max,temperature_2m_min&timezone=Asia%2FSeoul")
    c.ok(r3.get("status") == 200 and "temperature_2m_max" in (r3.get("body") or ""), "Open-Meteo 날씨 200")
    r4 = post_net("https://geocoding-api.open-meteo.com/v1/search?name=%EA%B8%B0%EC%9E%A5&language=ko&count=3")
    c.ok(r4.get("status") == 200 and "results" in (r4.get("body") or ""), "지역 검색(Geocoding) 200")
    r5 = post_net("https://www.googleapis.com/oauth2/v3/userinfo")
    c.ok(r5.get("status") == 0 and "허용되지 않은" in (r5.get("error") or ""), "허용 밖 주소는 거절", str(r5)[:80])
    r6 = post_net("https://api.finance.naver.com/siseJson.naver?symbol=KOSPI", method="POST")
    c.ok(r6.get("status") == 0 and "읽기" in (r6.get("error") or ""), "읽기 아닌 요청은 거절", str(r6)[:80])


# ---------------------------------------------------------------- C·D. 화면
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
  const tx = db.transaction(['days'], 'readwrite');
  const st = tx.objectStore('days');
  st.put(mk('2026-12-08', { memo: '점검용 하루 메모', weather: null }));
  st.put(mk('2026-12-09', { memo: '오늘 메모', schedules: [{ id: 's1', time: '09:00', title: '점검', done: false }] }));
  st.put(mk('2026-12-06'));
  await new Promise(r => { tx.oncomplete = r; });
  return true;
}"""

PEN_STROKE = r"""(box) => {
  const cv = document.querySelector('#dpCanvas');
  const mk = (type, x, y, pr, kind) => new PointerEvent(type, {
    pointerId: 11, pointerType: kind || 'pen', pressure: pr,
    clientX: box.x + x * box.w, clientY: box.y + y * box.h,
    bubbles: true, cancelable: true, isPrimary: true, button: 0, buttons: type === 'pointerup' ? 0 : 1 });
  cv.dispatchEvent(mk('pointerdown', 0.12, 0.18, 0.6));
  for (let i = 1; i <= 30; i++) {
    cv.dispatchEvent(mk('pointermove', 0.12 + i * 0.026, 0.18 + Math.sin(i / 3.2) * 0.1, 0.35 + (i % 6) / 12));
  }
  cv.dispatchEvent(new PointerEvent('pointerup', { pointerId: 11, pointerType: 'pen', bubbles: true }));
  return true;
}"""


def box_of(pg, sel="#dpCanvas"):
    return pg.evaluate(f"(()=>{{const c=document.querySelector('{sel}');if(!c)return null;const b=c.getBoundingClientRect();return {{x:b.x,y:b.y,w:b.width,h:b.height}}}})()")


def section_cd(c):
    from playwright.sync_api import sync_playwright
    print("\nC. PC 화면 — 날씨 지역 · 주가 / D. 손글씨")
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 940})
        pg = ctx.new_page()
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "/api/update" not in m.text else None)
        pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
        pg.goto(f"http://127.0.0.1:{PORT}/index.html")
        pg.wait_for_timeout(900)
        pg.evaluate(FIXED_DATE)
        pg.evaluate(SEED)
        pg.reload()
        pg.wait_for_timeout(1200)
        pg.evaluate(FIXED_DATE)
        c.ok(pg.evaluate("window.NurungjiTest.platformKind()") == "pc", "PC 로 인식 (127.0.0.1)")

        # ---- C1. 날씨 지역
        pg.evaluate("document.querySelector('#weatherPlaceBtn').click()")
        pg.wait_for_timeout(250)
        c.ok(not pg.evaluate("document.querySelector('#weatherPlaceModal').classList.contains('hidden')"), "지역 창이 열린다")
        c.ok("서울" in pg.inner_text("#wpCurrent"), "기본 지역은 서울", pg.inner_text("#wpCurrent"))
        pg.fill("#wpQuery", "기장")
        pg.click("#wpSearch")
        pg.wait_for_timeout(2500)
        items = pg.query_selector_all("#wpResults .wp-item")
        c.ok(len(items) >= 1, "‘기장’ 검색 결과가 나온다", pg.inner_text("#wpNote")[:80])
        if items:
            c.ok("부산" in items[0].inner_text() or "기장" in items[0].inner_text(), "결과에 부산·기장이 보인다", items[0].inner_text())
            items[0].click()
        pg.wait_for_timeout(400)
        place = pg.evaluate("JSON.stringify(window.NurungjiTest.weatherPlace())")
        c.ok("기장" in place or "부산" in place, "검색 결과가 지역으로 저장된다", place)
        pg.screenshot(path=str(SHOT / "10_weather_place_search.png"))

        # 빠른 선택으로 울산 → 날씨 가져오기
        pg.evaluate("window.NurungjiTest.openWeatherPlace()")
        pg.wait_for_timeout(150)
        pg.click("#wpPresets .wp-chip[data-preset='울산']")
        pg.wait_for_timeout(300)
        c.ok("울산" in pg.evaluate("window.NurungjiTest.weatherPlace().name"), "빠른 선택(울산)으로 저장")
        pg.evaluate("document.querySelector('#viewDay, [data-view=day]') && null")
        pg.evaluate("window.NurungjiTest && null")
        pg.evaluate("document.querySelector('.tab[data-view]') || null")
        # 일간으로 이동
        pg.evaluate("(()=>{const b=[...document.querySelectorAll('.tab')].find(x=>x.dataset.view==='day');if(b)b.click();})()")
        pg.wait_for_timeout(900)
        c.ok(pg.evaluate("!document.querySelector('#dayView').classList.contains('hidden')"), "일간 화면")
        pg.click("#weatherFetch")
        pg.wait_for_timeout(6000)
        temp = pg.input_value("#tempInput")
        c.ok(bool(temp), "울산 날씨로 기온이 채워진다", temp)
        c.ok("울산" in pg.inner_text("#toast") or "울산" in pg.inner_text("#weatherPlaceBtn"), "안내에 고른 지역 이름이 나온다",
             pg.inner_text("#toast"))
        pg.screenshot(path=str(SHOT / "11_weather_ulsan_day.png"))

        # ---- C2. 주가 (PC 에서 대행으로)
        acc = pg.evaluate("!document.querySelector('#accountCard').classList.contains('hidden')")
        print("    (계좌 카드 표시:", acc, ")")
        pg.evaluate("window.NurungjiTest.fetchIndexes()")
        pg.wait_for_timeout(7000)
        note = pg.inner_text("#idxNote")
        kospi = pg.evaluate("(()=>{const d=window.NurungjiTest&&null;const el=document.querySelector('#stripKospi');return el?el.textContent.trim():''})()")
        print("    idx note:", note, "| strip:", kospi)
        c.ok("HTTP 0" not in note and "불러오지 못했습니다" not in note, "PC 에서 지수 요청이 실패하지 않는다", note)
        got = pg.evaluate("""async () => {
          const db = await new Promise((res) => { const q = indexedDB.open('nurungji-diary', 3); q.onsuccess = () => res(q.result); });
          const row = await new Promise((res) => { const r = db.transaction('days').objectStore('days').get('2026-12-09'); r.onsuccess = () => res(r.result); });
          return row && row.account && row.account.index ? row.account.index : null;
        }""")
        c.ok(bool(got), "그날 기록에 지수가 들어간다", json.dumps(got, ensure_ascii=False)[:160] if got else "없음")
        if got:
            kp = got.get("kospi") or {}
            c.ok(float(kp.get("value") or 0) > 100, "코스피 값이 들어 있다", str(kp.get("value")))
            c.ok(bool(got.get("kosdaq")), "코스닥도 함께", str((got.get("kosdaq") or {}).get("value")))
        pg.screenshot(path=str(SHOT / "12_pc_index.png"))

        # ---- D1. 손글씨: 주간 칸
        pg.evaluate("(()=>{const b=[...document.querySelectorAll('.tab')].find(x=>x.dataset.view==='week');if(b)b.click();})()")
        pg.wait_for_timeout(900)
        pg.evaluate("window.NurungjiTest.setPenMode(true)")
        pg.wait_for_timeout(400)
        c.ok(pg.evaluate("document.querySelector('#weekDiary').classList.contains('pen-mode')"), "손글씨 모드 표시")
        cells = pg.query_selector_all("#wdPage .wd-day")
        c.ok(len(cells) == 7, "주간 날짜 칸 7개", str(len(cells)))
        # v1.5.8 — 주간 칸은 판을 열지 않고 종이 위에 바로 긋는다(tools/test_v158.py 가 본다).
        #   여기서는 일간 손글씨 카드가 여는 것과 같은 호출로 판을 연다.
        pg.evaluate("async () => { await window.NurungjiTest.openDrawPad('day', '2026-12-09', null); }")
        pg.wait_for_timeout(600)
        st = pg.evaluate("JSON.stringify(window.NurungjiTest.padState())")
        c.ok('"on":true' in st, "손글씨 판이 열린다", st)
        c.ok('"2026-12-09"' in st, "그 날짜로 열린다", st)
        # 팜 리젝션: 손가락은 긋지 않는다(PC 기본은 손가락·마우스 허용이므로 펜슬만으로 바꿔 확인)
        pg.click("#dpPenOnly")
        pg.wait_for_timeout(150)
        c.ok(pg.evaluate("window.NurungjiTest.padState().pencilOnly") is True, "[펜슬만] 으로 바꿀 수 있다")
        bx = box_of(pg)
        pg.evaluate("""(box) => {
          const cv = document.querySelector('#dpCanvas');
          const mk = (type, x, y) => new PointerEvent(type, { pointerId: 21, pointerType: 'touch',
            clientX: box.x + x*box.w, clientY: box.y + y*box.h, bubbles: true, cancelable: true, isPrimary: true });
          cv.dispatchEvent(mk('pointerdown', 0.3, 0.3)); cv.dispatchEvent(mk('pointermove', 0.5, 0.5));
          cv.dispatchEvent(new PointerEvent('pointerup', { pointerId: 21, pointerType: 'touch', bubbles: true }));
        }""", bx)
        pg.wait_for_timeout(200)
        c.ok(pg.evaluate('document.querySelectorAll("#dpCanvas")[0] && true'), "캔버스 있음")
        c.ok(pg.evaluate("window.NurungjiTest.padState().strokes") == 0, "펜슬만 모드에서 손가락은 긋지 않는다(팜 리젝션)")
        # 펜으로 긋기
        pg.evaluate(PEN_STROKE, bx)
        pg.wait_for_timeout(200)
        c.ok(pg.evaluate("window.NurungjiTest.padState().strokes") == 1, "펜으로 한 획")
        ink1 = pg.evaluate("window.NurungjiTest.padInk()")
        c.ok(ink1 > 0, "캔버스에 잉크가 찍힌다", str(ink1))
        # 형광펜 + 색 + 굵기
        pg.click("#dpTools .dp-tool[data-tool='hi']")
        pg.click("#dpColors .dp-color[data-color='#E8B21A']")
        pg.click("#dpSizes .dp-size[data-size='1.9']")
        pg.wait_for_timeout(120)
        c.ok(pg.evaluate("window.NurungjiTest.padState().tool") == "hi", "형광펜에 색·굵기를 함께 고를 수 있다", pg.evaluate("window.NurungjiTest.padState().tool"))
        c.ok(pg.evaluate("window.NurungjiTest.padState().color") == "#E8B21A", "고른 색이 그대로 쓰인다")
        c.ok(abs(pg.evaluate("window.NurungjiTest.padState().size") - 1.9) < 0.01, "고른 굵기가 그대로 쓰인다")
        bx = box_of(pg)
        pg.evaluate(PEN_STROKE, bx)
        pg.wait_for_timeout(150)
        c.ok(pg.evaluate("window.NurungjiTest.padState().strokes") == 2, "형광펜 획 추가")
        # 되돌리기
        pg.click("#dpUndo")
        pg.wait_for_timeout(200)
        c.ok(pg.evaluate("window.NurungjiTest.padState().strokes") == 1, "되돌리기로 한 획 지움")
        # 지우개
        pg.click("#dpTools .dp-tool[data-tool='er']")
        bx = box_of(pg)
        pg.evaluate(PEN_STROKE, bx)
        pg.wait_for_timeout(200)
        c.ok(pg.evaluate("window.NurungjiTest.padState().strokes") == 2, "지우개도 획으로 쌓인다")
        # 지우개가 지운 자리에 다시 펜으로 그어 둔다 (칸에 보이는 잉크 확인용)
        pg.click("#dpTools .dp-tool[data-tool='pen']")
        bx = box_of(pg)
        pg.evaluate("""(box) => {
          const cv = document.querySelector('#dpCanvas');
          const mk = (type, x, y, pr) => new PointerEvent(type, { pointerId: 31, pointerType: 'pen', pressure: pr,
            clientX: box.x + x*box.w, clientY: box.y + y*box.h, bubbles: true, cancelable: true, isPrimary: true, button: 0 });
          cv.dispatchEvent(mk('pointerdown', 0.12, 0.72, 0.6));
          for (let i = 1; i <= 26; i++) cv.dispatchEvent(mk('pointermove', 0.12 + i*0.03, 0.72 + Math.cos(i/3)*0.06, 0.5));
          cv.dispatchEvent(new PointerEvent('pointerup', { pointerId: 31, pointerType: 'pen', bubbles: true }));
        }""", bx)
        pg.wait_for_timeout(150)
        c.ok(pg.evaluate("window.NurungjiTest.padState().strokes") == 3, "펜으로 다시 그어 둔다")
        pg.screenshot(path=str(SHOT / "20_pad_tools.png"))
        # 저장
        pg.click("#dpSave")
        pg.wait_for_timeout(1200)
        c.ok(pg.evaluate("window.NurungjiTest.padState().on") is False, "저장하면 판이 닫힌다")
        saved = pg.evaluate("""async () => {
          const db = await new Promise((res) => { const q = indexedDB.open('nurungji-diary', 3); q.onsuccess = () => res(q.result); });
          const row = await new Promise((res) => { const r = db.transaction('days').objectStore('days').get('2026-12-09'); r.onsuccess = () => res(r.result); });
          return row && row.draw ? { n: row.draw.strokes.length, ar: row.draw.ar, p: row.draw.strokes[0].p.length,
                   m: row.draw.strokes.map(s => s.m).join(',') } : null;
        }""")
        c.ok(bool(saved) and saved["n"] == 3, "그날 기록(day.draw)에 벡터 획 3개가 남는다", json.dumps(saved, ensure_ascii=False))
        inkc = pg.evaluate("window.NurungjiTest.drawInkOf(\"#wdPage canvas[data-dk='d:2026-12-09']\")")
        c.ok(inkc > 0, "주간 칸 canvas 에 잉크가 찍힌다", str(inkc))
        pg.evaluate("window.NurungjiTest.setPenMode(false)")
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(SHOT / "21_week_ink.png"))

        # ---- D2. 다시 열어도 남는다
        pg.reload()
        pg.wait_for_timeout(1500)
        pg.evaluate(FIXED_DATE)
        ink2 = pg.evaluate("window.NurungjiTest.drawInkOf(\"#wdPage canvas[data-dk='d:2026-12-09']\")")
        c.ok(ink2 > 0, "새로 열어도 주간 칸에 그림이 남아 있다", str(ink2))

        # ---- D3. MEMO 칸
        # v1.5.8 — 주간 MEMO 칸도 판이 아니라 종이 위에 바로 긋는다. 판 자체(도구·저장 모양)는
        #   예전 그대로인지 같은 호출로 확인한다.
        pg.evaluate("async () => { await window.NurungjiTest.openDrawPad('wm', '2026-12-06', null); }")
        pg.wait_for_timeout(600)
        st2 = pg.evaluate("JSON.stringify(window.NurungjiTest.padState())")
        c.ok('"kind":"wm"' in st2, "MEMO 칸을 누르면 메모 손글씨 판이 열린다", st2)
        pg.click("#dpPenOnly")            # PC 는 손가락·마우스도 → 펜슬만으로
        bx = box_of(pg)
        pg.evaluate(PEN_STROKE, bx)
        pg.wait_for_timeout(150)
        pg.click("#dpSave")
        pg.wait_for_timeout(1200)
        wm = pg.evaluate("""async () => {
          const db = await new Promise((res) => { const q = indexedDB.open('nurungji-diary', 3); q.onsuccess = () => res(q.result); });
          const row = await new Promise((res) => { const r = db.transaction('days').objectStore('days').get('2026-12-06'); r.onsuccess = () => res(r.result); });
          return row && row.weekMemo && row.weekMemo.draw ? row.weekMemo.draw.strokes.length : 0;
        }""")
        c.ok(wm >= 1, "MEMO 칸 그림은 그 주 일요일 기록(weekMemo.draw)에 담긴다", str(wm))
        pg.evaluate("window.NurungjiTest.setPenMode(false)")
        pg.wait_for_timeout(300)

        # ---- D4. PDF 장에도 찍힌다
        pdf = pg.evaluate("""async () => {
          const r = await window.NurungjiTest.buildMonthPrint(2026, 12);
          const pages = document.querySelectorAll('#yearPrint .year-page');
          const cv = document.querySelectorAll('#yearPrint canvas[data-dk]');
          const inked = window.NurungjiTest.drawInkOf(\"#yearPrint canvas[data-dk='d:2026-12-09']\");
          window.NurungjiTest.clearYearPrint();
          return { pages: pages.length, canvases: cv.length, inked: inked };
        }""")
        c.ok(pdf["pages"] >= 4, "12월 PDF 장이 만들어진다", str(pdf))
        c.ok(pdf["canvases"] >= 1, "PDF 장에 그림 canvas 가 있다", str(pdf))
        c.ok(pdf["inked"] > 0, "PDF 장 canvas 에도 잉크가 찍힌다", str(pdf["inked"]))

        # ---- D5. 일간 화면 손글씨 카드
        pg.evaluate("(()=>{const b=[...document.querySelectorAll('.tab')].find(x=>x.dataset.view==='day');if(b)b.click();})()")
        pg.wait_for_timeout(1000)
        ink_day = pg.evaluate("window.NurungjiTest.drawInkOf('#dayDrawCanvas')")
        c.ok(ink_day > 0, "일간 화면 카드에도 같은 그림이 보인다", str(ink_day))
        pg.click("#dayDrawWrap")
        pg.wait_for_timeout(700)
        st3 = pg.evaluate("JSON.stringify(window.NurungjiTest.padState())")
        c.ok('"on":true' in st3 and "2026-12-09" in st3, "일간 카드를 누르면 그 날짜 손글씨 판", st3)
        pg.screenshot(path=str(SHOT / "23_day_draw_card.png"))
        pg.evaluate("window.NurungjiTest.closeDrawPad()")
        pg.wait_for_timeout(300)

        # ---- D6. 백업·동기화 모양
        bk = pg.evaluate("""async () => {
          const b = await window.NurungjiTest.buildBackup();
          const d = b.days.find(x => x.date === '2026-12-09');
          const s = b.days.find(x => x.date === '2026-12-06');
          return { draw: d && d.draw ? d.draw.strokes.length : 0, memoDraw: s && s.weekMemo && s.weekMemo.draw ? s.weekMemo.draw.strokes.length : 0 };
        }""")
        c.ok(bk["draw"] >= 3, "백업(JSON)에 그날 그림이 실린다", str(bk))
        c.ok(bk["memoDraw"] >= 1, "백업에 MEMO 칸 그림도 실린다", str(bk))
        pg.screenshot(path=str(SHOT / "22_week_memo_ink.png"), full_page=False)
        b.close()
    real = [e for e in errors if "404" not in e]
    c.ok(not real, "화면 오류 없음", "; ".join(real[:3]))


def main():
    SHOT.mkdir(parents=True, exist_ok=True)
    c = Checker()
    section_a(c)
    proc = None
    try:
        proc, _tmp = start_server()
        section_b(c)
        section_cd(c)
    finally:
        if proc:
            proc.kill()
    print(f"\n결과: {c.pass_n} 통과 · {len(c.fail)} 실패")
    for f in c.fail:
        print("  ✗ " + f)
    return 0 if not c.fail else 1


if __name__ == "__main__":
    sys.exit(main())
