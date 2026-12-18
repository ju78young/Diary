#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""📌 v1.7.2 점검 — 오늘 버튼 확대 · ⇅ 일간 화면 카드 순서 변경

    python3 tools/test_v172.py

확인하는 것
  A. 정적 — 버전 1.7.2 / versionCode 46 / sw 캐시 1.7.2 · docs 사본 일치 · 공개 파일에 비밀값 없음
     · 오늘 버튼 확대 CSS · 순서 변경 UI(일간 [⇅ 순서 변경] · 모달 · 설정 [⇅ 카드 순서 바꾸기])
     · localStorage(settings.dayOrder) · 백업/동기화 prefs(dayOrder) · 옛 데이터와 호환
  B. 오늘 버튼 — 360/390 폰 · 768/1024 아이패드 · 1440 PC 에서 높이·글자·너비가 다른 버튼보다 크고
     한 줄에 겹치지 않으며 가로로 넘치지 않는다 · 글자가 잘리지 않는다 · 누르면 오늘로 이동한다
  C. 일간 카드 순서 변경 — [순서 변경] → 모달 12개 · ▲/▼ 로 옮기면 화면 차례가 바로 바뀐다
     (DOM 순서는 그대로, CSS order 만 바뀜) · 새로고침(앱 재시작) 뒤에도 유지 · localStorage 저장
     · prefs·JSON 백업에 실림 · 더 새 prefs 를 받으면 적용(옛 설정·dayOrder 없는 옛 기기와 호환)
     · 기본 순서로 되돌리기 · 꺼 둔 항목(field-off)과 함께 써도 유지 · 바꾼 뒤에도 입력·저장 된다
  D. 화면 — 폰 360·390 / 아이패드 1024 / PC 1440 가로 넘침 없음 + 스크린샷
"""
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DESKTOP = ROOT / "desktop"
OUT = ROOT / "preview_run" / "v172"
PKG = OUT / "누룽지 다이어리 PC"
SHOT = OUT

DEFAULT_ORDER = ["weather", "shift", "ev", "meds", "mood", "meals",
                 "schedule", "journal", "memo", "photos", "draw", "account"]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()
BASE = "http://127.0.0.1:%d/" % PORT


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

    def summary(self):
        total = self.pass_n + len(self.fail)
        print("\n결과: %d/%d 통과" % (self.pass_n, total))
        for f in self.fail:
            print("  실패:", f)
        return 1 if self.fail else 0


def build_package():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    subprocess.run([sys.executable, str(DESKTOP / "build_pc.py"), "--out", str(OUT)],
                   check=True, cwd=str(DESKTOP), stdout=subprocess.DEVNULL)


def start_server():
    proc = subprocess.Popen([sys.executable, "server.py", "--no-open", "--port", str(PORT), "--mock"],
                            cwd=str(PKG), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            with urllib.request.urlopen(BASE + "api/info", timeout=1) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.25)
    proc.terminate()
    raise SystemExit("서버가 뜨지 않았습니다")


def static_checks(c):
    print("· A. 정적")
    srv = (DESKTOP / "server.py").read_text(encoding="utf-8")
    sync = (WWW / "sync.js").read_text(encoding="utf-8")
    app = (WWW / "app.js").read_text(encoding="utf-8")
    css = (WWW / "styles.css").read_text(encoding="utf-8")
    idx = (WWW / "index.html").read_text(encoding="utf-8")
    sw = (WWW / "sw.js").read_text(encoding="utf-8")
    gradle = (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    bpc = (DESKTOP / "build_pc.py").read_text(encoding="utf-8")

    # 버전은 build_pc.py 한 곳에서 읽는다 (v1.7.3 이후 패치 번호가 올라가도 이 점검이 그대로 통과)
    mver = re.search(r'VERSION = "([\d.]+)"', bpc)
    ver = mver.group(1) if mver else ""
    mg = re.search(r'versionCode = (\d+)', gradle)
    c.ok(bool(ver) and ('APP_VERSION = "%s"' % ver) in srv, "server.py 버전 %s" % ver)
    c.ok(("const VERSION = '%s';" % ver) in sync, "sync.js 버전 %s" % ver)
    c.ok(('VERSION = "%s"' % ver) in bpc, "build_pc.py 버전 %s" % ver)
    c.ok(('versionName = "%s"' % ver) in gradle and mg is not None and int(mg.group(1)) >= 46,
         "앱 versionName %s · versionCode %s(>=46)" % (ver, mg.group(1) if mg else "?"))
    c.ok(("?v=%s" % ver) in idx, "index.html 자산 버전 %s" % ver)
    c.ok(("nurungji-diary-%s" % ver) in sw, "sw.js 캐시 %s" % ver)
    c.ok(("return v || '%s'" % ver) in app, "app.js 기본 버전 %s" % ver)
    for f in ("sync.js", "app.js", "index.html", "sw.js", "styles.css"):
        same = (ROOT / "docs" / f).read_text(encoding="utf-8") == (WWW / f).read_text(encoding="utf-8")
        c.ok(same, "docs/%s 가 앱 자산과 같다" % f)
    c.ok((DESKTOP / "sync.js").read_text(encoding="utf-8") == sync, "desktop/sync.js 가 앱 자산과 같다")

    bad = []
    for p in list(ROOT.glob("app/src/main/assets/www/*")) + list(ROOT.glob("docs/*")) + \
             [ROOT / "desktop" / "server.py", ROOT / "desktop" / "build_pc.py", ROOT / "README.md"]:
        if not p.is_file() or p.suffix.lower() not in (".js", ".html", ".py", ".md", ".json", ".css"):
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        if (re.search(r"GOCSPX-[A-Za-z0-9_-]{15,}", t) or re.search(r"ghp_[A-Za-z0-9]{25,}", t)
                or re.search(r"github_pat_[A-Za-z0-9_]{20,}", t)):
            bad.append(str(p.relative_to(ROOT)))
    c.ok(not bad, "공개 파일에 보안 비밀·토큰 없음", ",".join(bad))

    # 요청 1 — 오늘 버튼 확대
    c.ok('id="todayBtn" class="chip today"' in idx or 'class="chip today" id="todayBtn"' in idx,
         "상단 오늘 버튼(#todayBtn)")
    v172 = css[css.find("v1.7.2"):] if "v1.7.2" in css else ""
    c.ok("v1.7.2" in css and ".topbar-actions .chip.today{" in v172, "v1.7.2 오늘 버튼 CSS 규칙")
    m = re.search(r"\.topbar-actions \.chip\.today\{[^}]*\}", v172)
    rule = m.group(0) if m else ""
    c.ok("min-height:52px" in rule and "font-size:19px" in rule and "padding:12px 24px" in rule,
         "오늘 버튼 기본 높이 52px · 글자 19px · 좌우 여백 24px", rule[:120])
    c.ok("flex:1.4 1 0" in rule, "오늘 버튼이 다른 버튼보다 넓게 차지(flex 1.4)")
    c.ok("body.web-mode .topbar-actions .chip.today{flex:0 0 auto}" in v172, "아이패드 웹 모드에서도 오늘 버튼 확대 유지")
    c.ok("@media (max-width:400px)" in v172 and "font-size:17.5px" in v172, "360px 폰에서도 오늘 버튼 글자 17.5px")

    # 요청 2 — 일간 카드 순서 변경
    c.ok('id="dayOrderBtn"' in idx and "⇅ 순서 변경" in idx, "일간 화면 [⇅ 순서 변경] 버튼")
    c.ok('id="dayOrderModal"' in idx and 'id="dayOrderList"' in idx, "순서 변경 모달 · 목록")
    c.ok('id="dayOrderReset"' in idx and "기본 순서로 되돌리기" in idx, "[기본 순서로 되돌리기] 버튼")
    c.ok('id="dayOrderDone"' in idx and "완료" in idx, "[완료] 버튼")
    c.ok('id="dayOrderOpen"' in idx and "카드 순서 바꾸기" in idx, "설정의 [⇅ 카드 순서 바꾸기] 버튼")
    for fn in ("normalizeDayOrder", "dayOrderList", "isDefaultDayOrder", "setDayOrder",
               "resetDayOrder", "moveDayField", "applyDayOrder", "paintDayOrderPanel"):
        c.ok(("function %s" % fn) in app, "app.js %s" % fn)
    c.ok("settings.dayOrder" in app and "dayOrder: null" in app, "settings.dayOrder 저장 자리")
    c.ok("applyDayOrder();" in app and "el.style.order" in app, "카드에 CSS order 로 반영(DOM 유지)")
    c.ok("hasOrder = Array.isArray(prefs.dayOrder)" in app and "dayOrder: dayOrderList()" in app,
         "동기화·백업 prefs 에 dayOrder 포함 · 옛 prefs 와 호환")
    c.ok("#dayView .card.field-off{display:none !important}" in css, "기존 항목 숨김 규칙 유지")
    c.ok(".do-row{" in v172 and ".do-row .mini-btn{" in v172, "순서 변경 줄 CSS")
    c.ok("dayOrder: () => dayOrderList()" in app, "NurungjiDiary.dayOrder 공개")


MEASURE_JS = """() => {
  const r = el => {
    const b = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return { x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom,
             fs: parseFloat(cs.fontSize), fw: parseInt(cs.fontWeight, 10) || 400,
             cw: el.clientWidth, sw: el.scrollWidth };
  };
  const chips = [...document.querySelectorAll('.topbar-actions .chip')];
  return {
    today: r(document.querySelector('#todayBtn')),
    chips: chips.map(c => Object.assign({ id: c.id }, r(c))),
    vw: window.innerWidth, docW: document.documentElement.scrollWidth
  };
}"""


def today_checks(page, c):
    print("\n· B. 오늘 버튼 크기")
    page.evaluate("() => window.NurungjiTest.openDay('2026-12-18')")
    page.wait_for_timeout(700)
    sizes = {}
    for name, w, h in (("phone360", 360, 800), ("phone390", 390, 844), ("ipad768", 768, 1024),
                       ("ipad1024", 1024, 1366), ("pc1440", 1440, 900)):
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(350)
        m = page.evaluate(MEASURE_JS)
        sizes[name] = m
        t = m["today"]
        others = [x for x in m["chips"] if x["id"] != "todayBtn"]
        same_row = len({round(x["y"]) for x in m["chips"]}) == 1
        no_clip = all(x["sw"] <= x["cw"] + 1 for x in m["chips"])
        in_view = m["chips"][-1]["right"] <= m["vw"] + 0.5 and m["chips"][0]["x"] >= 0
        no_overlap = all(m["chips"][i]["right"] <= m["chips"][i + 1]["x"] + 0.5
                         for i in range(len(m["chips"]) - 1))
        c.ok(same_row and no_overlap and in_view and m["docW"] <= m["vw"],
             "%s — 버튼 4개가 한 줄 · 겹침 없음 · 화면 안" % name,
             "row=%s right=%.0f vw=%d docW=%d" % ([round(x["y"]) for x in m["chips"]], m["chips"][-1]["right"], m["vw"], m["docW"]))
        c.ok(no_clip, "%s — 버튼 글자가 잘리지 않는다" % name,
             str([(x["id"], x["cw"], x["sw"]) for x in m["chips"]]))
        if name.startswith("phone"):
            c.ok(t["h"] >= 48 and t["fs"] >= 17, "%s — 오늘 버튼 높이 %.0fpx · 글자 %.1fpx (≥48 · ≥17)" % (name, t["h"], t["fs"]))
            c.ok(t["w"] > max(x["w"] for x in others) and t["fs"] >= max(x["fs"] for x in others) + 4,
                 "%s — 오늘 버튼이 다른 버튼보다 넓고 글자가 크다 (%.0fpx vs %.0fpx · %.1f vs %.1f)" % (
                     name, t["w"], max(x["w"] for x in others), t["fs"], max(x["fs"] for x in others)))
            c.ok(t["h"] > 40 and t["fw"] >= 800, "%s — 오늘 버튼 버티컬 터치 영역 %.0fpx · 굵기 %d" % (name, t["h"], t["fw"]))
        else:
            c.ok(t["h"] >= 48 and t["fs"] >= 18, "%s — 오늘 버튼 높이 %.0fpx · 글자 %.1fpx (≥48 · ≥18)" % (name, t["h"], t["fs"]))
            c.ok(t["h"] >= max(x["h"] for x in others) - 0.5, "%s — 다른 버튼보다 높이가 작지 않다" % name)

    # 누르면 오늘로 이동
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    page.evaluate("() => window.NurungjiTest.openDay('2026-12-01')")
    page.wait_for_timeout(500)
    page.click("#todayBtn")
    page.wait_for_timeout(900)
    res = page.evaluate("""() => {
      const d = new Date();
      const want = (d.getMonth() + 1) + '월 ' + d.getDate() + '일';
      const title = (document.querySelector('#viewTitle') || {}).textContent || '';
      const vis = !!document.querySelector('#dayView') && !document.querySelector('#dayView').classList.contains('hidden');
      return { want, title, vis };
    }""")
    c.ok(res["vis"] and res["want"] in res["title"], "오늘 버튼을 누르면 오늘 일간으로 이동", json.dumps(res, ensure_ascii=False))


VIS_ORDER_JS = """() => {
  const cards = [...document.querySelectorAll('#dayView .day-scroll > [data-field]')];
  const vis = cards.filter(el => !el.classList.contains('field-off') && getComputedStyle(el).display !== 'none')
    .map(el => ({ k: el.dataset.field, top: el.getBoundingClientRect().top, left: el.getBoundingClientRect().left }))
    .sort((a, b) => (Math.abs(a.top - b.top) > 3 ? a.top - b.top : a.left - b.left));
  return { visible: vis.map(o => o.k), dom: cards.map(el => el.dataset.field),
           orders: Object.fromEntries(cards.map(el => [el.dataset.field, el.style.order])) };
}"""


def order_checks(page, c, errs):
    print("\n· C. 일간 카드 순서 변경")
    page.set_viewport_size({"width": 390, "height": 844})
    page.evaluate("() => window.NurungjiTest.resetDayOrder()")
    page.evaluate("() => window.NurungjiTest.resetDayFields()")
    page.evaluate("() => window.NurungjiTest.openDay('2026-12-18')")
    page.wait_for_timeout(900)

    order0 = page.evaluate("() => window.NurungjiTest.dayOrder()")
    c.ok(order0 == DEFAULT_ORDER, "기본 순서 12개", str(order0))
    v0 = page.evaluate(VIS_ORDER_JS)
    c.ok(v0["dom"] == DEFAULT_ORDER and v0["visible"] == DEFAULT_ORDER,
         "처음 화면 차례 = 기본 순서 (DOM 순서도 그대로)", str(v0["visible"]))
    c.ok(v0["visible"][0] == "weather" and v0["visible"][-1] == "account", "첫 카드 날씨 · 마지막 카드 계좌")

    # 일간 화면의 [순서 변경] 버튼으로 모달 열기
    c.ok(page.is_visible("#dayOrderBtn"), "일간 화면에 [⇅ 순서 변경] 버튼이 보인다")
    btn_box = page.evaluate("() => { const b = document.querySelector('#dayOrderBtn').getBoundingClientRect(); return {w:b.width, h:b.height}; }")
    c.ok(btn_box["h"] >= 34 and btn_box["w"] >= 70, "순서 변경 버튼 터치 크기 %.0f×%.0f" % (btn_box["w"], btn_box["h"]))
    page.click("#dayOrderBtn")
    page.wait_for_timeout(400)
    c.ok(page.is_visible("#dayOrderModal") and page.evaluate("() => !document.querySelector('#dayOrderModal').classList.contains('hidden')"),
         "[순서 변경]을 누르면 순서 변경 창이 열린다")
    rows = page.evaluate("""() => [...document.querySelectorAll('#dayOrderList .do-row')].map(r => ({
      k: r.dataset.orderKey, num: r.querySelector('.do-num').textContent.trim(),
      label: r.querySelector('.do-label').textContent.trim(),
      upText: r.querySelector('.do-up').textContent.trim(), downText: r.querySelector('.do-down').textContent.trim(),
      upDis: r.querySelector('.do-up').disabled, downDis: r.querySelector('.do-down').disabled,
      upH: Math.round(r.querySelector('.do-up').getBoundingClientRect().height),
      downH: Math.round(r.querySelector('.do-down').getBoundingClientRect().height)
    }))""")
    c.ok(len(rows) == 12 and [r["k"] for r in rows] == DEFAULT_ORDER, "순서 변경 창에 카드 12개가 기본 차례로")
    c.ok(all(r["num"] == str(i + 1) for i, r in enumerate(rows)), "번호 1~12")
    c.ok(rows[0]["upDis"] and not rows[0]["downDis"] and rows[-1]["downDis"] and not rows[-1]["upDis"],
         "맨 위 ▲ · 맨 아래 ▼ 는 비활성")
    c.ok(all(r["upH"] >= 36 and r["downH"] >= 36 for r in rows), "▲▼ 버튼 높이 ≥36px (폰에서 누르기 쉽게)")
    c.ok(all("위로" in r["upText"] and "아래로" in r["downText"] and r["label"] for r in rows),
         "줄마다 이름과 ‘▲ 위로 · ▼ 아래로’ 글자")
    page.screenshot(path=str(SHOT / "v172_phone390_order_modal.png"))

    # ▼ 아래로 한 번 — 날씨를 근무현황 아래로
    page.click('#dayOrderList .do-btn[data-order-key="weather"][data-dir="1"]')
    page.wait_for_timeout(350)
    o1 = page.evaluate("() => window.NurungjiTest.dayOrder()")
    exp1 = ["shift", "weather", "ev", "meds", "mood", "meals", "schedule", "journal", "memo", "photos", "draw", "account"]
    c.ok(o1 == exp1, "▼ 아래로 — 날씨가 근무현황 아래로 이동", str(o1))

    # ▲ 위로 — 메모를 두 칸 위로, 계좌를 한 칸 위로
    for _ in range(2):
        page.click('#dayOrderList .do-btn[data-order-key="memo"][data-dir="-1"]')
        page.wait_for_timeout(250)
    page.click('#dayOrderList .do-btn[data-order-key="account"][data-dir="-1"]')
    page.wait_for_timeout(300)
    exp = ["shift", "weather", "ev", "meds", "mood", "meals", "memo", "schedule", "journal", "photos", "account", "draw"]
    o2 = page.evaluate("() => window.NurungjiTest.dayOrder()")
    c.ok(o2 == exp, "▲ 위로 — 메모·계좌 차례 바뀜", str(o2))
    c.ok(page.evaluate("() => document.querySelector('#dayOrderList .do-row').dataset.orderKey") == "shift",
         "창의 줄 순서도 바로 다시 그려진다")
    c.ok(page.evaluate("() => !document.querySelector('#dayOrderList .do-btn[data-order-key=\"memo\"][data-dir=\"-1\"]').disabled"),
         "옮긴 뒤에도 버튼 상태가 맞다")
    page.screenshot(path=str(SHOT / "v172_phone390_order_modal_b.png"))

    # 완료 → 일간 화면 차례가 바뀌었다
    page.click("#dayOrderDone")
    page.wait_for_timeout(350)
    c.ok(not page.is_visible("#dayOrderModal") or page.evaluate("() => document.querySelector('#dayOrderModal').classList.contains('hidden')"),
         "[완료]로 순서 변경 창 닫힘")
    v1 = page.evaluate(VIS_ORDER_JS)
    c.ok(v1["dom"] == DEFAULT_ORDER, "DOM 순서는 그대로 (기존 저장·기능 안 깨짐)")
    c.ok(v1["visible"] == exp, "일간 화면 카드가 바뀐 순서대로 놓인다", str(v1["visible"]))
    c.ok(v1["orders"]["memo"] == "7" and v1["orders"]["shift"] == "1", "카드 order = 1부터 차례대로")
    bar = page.evaluate("""() => {
      const barEl = document.querySelector('#dayOrderBar');
      const first = [...document.querySelectorAll('#dayView .day-scroll > [data-field]')]
        .filter(el => !el.classList.contains('field-off')).map(el => el.getBoundingClientRect().top)
        .sort((a, b) => a - b)[0];
      return { bar: barEl ? barEl.getBoundingClientRect().top : null, first };
    }""")
    c.ok(bar["bar"] is not None and bar["bar"] < bar["first"], "순서 안내 줄이 첫 카드 위에 그대로 있다", str(bar))
    page.evaluate("() => { const sc = document.querySelector('#views'); if (sc) sc.scrollTop = 0; const d = document.querySelector('#dayScroll'); if (d) d.scrollTop = 0; }")
    page.wait_for_timeout(200)
    page.screenshot(path=str(SHOT / "v172_phone390_order_changed.png"))
    page.evaluate("() => { const el = document.querySelector('#dayView [data-field=\"memo\"]'); if (el) el.scrollIntoView({block:'center'}); }")
    page.wait_for_timeout(300)
    page.screenshot(path=str(SHOT / "v172_phone390_order_memo_at_7.png"))

    # 저장 위치
    ls = page.evaluate("() => JSON.parse(localStorage.getItem('nurungji.settings.v1') || '{}')")
    c.ok(ls.get("dayOrder") == exp, "localStorage settings.dayOrder 에 저장", str(ls.get("dayOrder"))[:120])
    c.ok(ls.get("dayFieldsAt", 0) > 0 and ls.get("dayOrder") is not None, "바꾼 시각(dayFieldsAt)이 함께 저장")

    prefs = page.evaluate("() => window.NurungjiTest.prefs()")
    c.ok(prefs.get("dayOrder") == exp and prefs.get("updatedAt", 0) > 0, "prefs() 에 dayOrder·updatedAt 포함")
    c.ok(isinstance(prefs.get("dayFields"), dict) and len(prefs["dayFields"]) == 12, "prefs() 의 dayFields 그대로 유지")
    backup = page.evaluate("async () => { const b = await window.NurungjiTest.buildBackup(); return b.prefs; }")
    c.ok(backup.get("dayOrder") == exp and backup.get("dayFields"), "JSON 백업 prefs 에 dayOrder 포함")

    # 새로고침(앱을 껐다 켬) → 유지
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(1200)
    c.ok(page.evaluate("() => window.NurungjiTest.dayOrder()") == exp, "새로고침(앱 재시작) 뒤에도 순서 유지")
    page.evaluate("() => window.NurungjiTest.openDay('2026-12-18')")
    page.wait_for_timeout(900)
    v2 = page.evaluate(VIS_ORDER_JS)
    c.ok(v2["visible"] == exp, "새로고침 뒤 일간 화면 차례도 그대로", str(v2["visible"]))
    ls2 = page.evaluate("() => JSON.parse(localStorage.getItem('nurungji.settings.v1') || '{}').dayOrder")
    c.ok(ls2 == exp, "새로고침 뒤 localStorage.dayOrder 그대로")

    # 꺼 둔 항목과 함께
    page.evaluate("() => window.NurungjiDiary.setDayField('meds', false)")
    page.wait_for_timeout(400)
    v3 = page.evaluate(VIS_ORDER_JS)
    c.ok("meds" not in v3["visible"] and page.evaluate("() => document.querySelector('#dayView [data-field=\"meds\"]').classList.contains('field-off')"),
         "꺼 둔 항목(약 복용)은 순서를 바꿔도 그대로 숨김")
    c.ok(v3["visible"] == [k for k in exp if k != "meds"], "숨긴 항목을 뺀 나머지 차례는 그대로")
    c.ok(page.evaluate("() => window.NurungjiDiary.dayOrder()") == exp, "항목을 꺼도 저장된 순서는 그대로")
    page.evaluate("() => window.NurungjiDiary.resetDayFields()")
    page.wait_for_timeout(400)
    v4 = page.evaluate(VIS_ORDER_JS)
    c.ok(v4["visible"] == exp, "‘전부 보이기로 되돌리기’ 는 순서를 건드리지 않는다", str(v4["visible"]))

    # 바꾼 뒤에도 입력·저장 (메모 + 근무현황)
    page.evaluate("() => { const sc = document.querySelector('#views'); if (sc) sc.scrollTop = 0; }")
    page.fill("#memoInput", "순서를 바꾼 뒤 남긴 메모")
    page.wait_for_timeout(900)
    page.evaluate("() => { const el = document.querySelector('#memoInput'); if (el) el.blur(); }")
    page.wait_for_timeout(900)
    page.evaluate("() => { const b = document.querySelector('#shiftRow .s-btn[data-s=\"morning\"]'); if (b) b.click(); }")
    page.wait_for_timeout(700)
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(1200)
    saved = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-12-18'); return { memo: d.memo, shift: d.shift }; }")
    c.ok("순서를 바꾼 뒤 남긴 메모" in (saved.get("memo") or "") and saved.get("shift") == "morning",
         "순서를 바꾼 뒤에도 메모·근무현황 입력이 저장·복원된다", json.dumps(saved, ensure_ascii=False)[:120])

    # 설정 → [⇅ 카드 순서 바꾸기]
    page.evaluate("() => window.NurungjiTest.openDay('2026-12-18')")
    page.wait_for_timeout(700)
    page.click("#settingsBtn")
    page.wait_for_timeout(500)
    page.evaluate("() => { const el = document.querySelector('#dayFieldsList'); if (el) el.scrollIntoView({block:'center'}); }")
    page.wait_for_timeout(300)
    c.ok(page.is_visible("#dayOrderOpen"), "설정의 항목 칸 아래 [⇅ 카드 순서 바꾸기] 버튼")
    page.screenshot(path=str(SHOT / "v172_phone390_settings_order.png"))
    page.click("#dayOrderOpen")
    page.wait_for_timeout(400)
    c.ok(page.evaluate("() => !document.querySelector('#dayOrderModal').classList.contains('hidden')"), "설정에서도 순서 변경 창이 열린다")
    c.ok(page.evaluate("() => [...document.querySelectorAll('#dayOrderList .do-row')].map(r => r.dataset.orderKey).join(',')") == ",".join(exp),
         "설정에서 연 창도 저장된 순서를 보여 준다")
    page.screenshot(path=str(SHOT / "v172_phone390_order_modal_from_settings.png"))
    # 뒤로 가기(안드로이드) — 순서 창만 먼저 닫힌다
    back1 = page.evaluate("() => { const r = window.NurungjiApp.handleBack(); return { r, order: document.querySelector('#dayOrderModal').classList.contains('hidden'), settings: document.querySelector('#settingsModal').classList.contains('hidden') }; }")
    c.ok(back1["r"] and back1["order"] and not back1["settings"], "뒤로 가기 1번 — 순서 창만 닫히고 설정 창은 남는다", str(back1))
    page.click('[data-close="settingsModal"]')
    page.wait_for_timeout(300)

    # 다른 기기 prefs 적용 — 더 새것만
    api_res = page.evaluate("""(exp) => {
      const api = window.NurungjiDiary;
      const rev = exp.slice().reverse();
      const old = api.applyPrefs({ dayFields: api.dayFields(), dayOrder: rev, updatedAt: 1 });
      const still = api.dayOrder();
      const ts = Date.now() + 5000;
      const ok1 = api.applyPrefs({ dayOrder: rev, updatedAt: ts });
      const after1 = api.dayOrder();
      const fieldsAfter1 = api.dayFields();
      const ok2 = api.applyPrefs({ dayFields: Object.assign({}, api.dayFields(), { weather: false }), updatedAt: ts + 5000 });
      const after2 = api.dayOrder();
      const fields2 = api.dayFields();
      return { old, still: still.join(','), ok1, after1: after1.join(','), rev: rev.join(','), fieldsAfter1,
               ok2, after2: after2.join(','), weather2: fields2.weather };
    }""", exp)
    c.ok(api_res["old"] is False and api_res["still"] == ",".join(exp), "옛 updatedAt 의 prefs 는 무시")
    c.ok(api_res["ok1"] is True and api_res["after1"] == api_res["rev"], "더 새 prefs(dayOrder 만 있어도) 를 받으면 차례가 바뀐다")
    c.ok(all(v is True for v in api_res["fieldsAfter1"].values()), "dayOrder 만 있는 prefs 는 항목 표시 설정을 건드리지 않는다")
    c.ok(api_res["ok2"] is True and api_res["after2"] == api_res["rev"] and api_res["weather2"] is False,
         "옛 기기(dayOrder 없는) prefs 는 항목만 적용하고 이 기기의 순서는 지킨다")
    c.ok(page.evaluate("() => window.NurungjiTest.dayOrder()") == [k for k in reversed(exp)], "applyPrefs 로 바뀐 차례가 앱에 반영")
    page.evaluate("() => window.NurungjiDiary.resetDayOrder()")
    page.wait_for_timeout(300)
    page.evaluate("() => window.NurungjiDiary.resetDayFields()")
    page.wait_for_timeout(300)
    c.ok(page.evaluate("() => window.NurungjiTest.dayOrder()") == DEFAULT_ORDER, "기본 순서로 되돌리기 → 기본 순서")
    c.ok(page.evaluate("() => JSON.parse(localStorage.getItem('nurungji.settings.v1')).dayOrder === null"),
         "기본으로 되돌리면 localStorage.dayOrder 는 null")
    c.ok(page.evaluate("() => window.NurungjiTest.prefs().dayOrder") == DEFAULT_ORDER, "되돌린 뒤 prefs.dayOrder 는 기본 순서")
    c.ok(not errs, "일간·설정 화면 JS 오류 없음", str(errs[:2]))

    # 모달 [기본 순서로 되돌리기] 버튼
    page.click("#dayOrderBtn")
    page.wait_for_timeout(350)
    page.click('#dayOrderList .do-btn[data-order-key="ev"][data-dir="-1"]')
    page.wait_for_timeout(250)
    page.click('#dayOrderList .do-btn[data-order-key="ev"][data-dir="-1"]')
    page.wait_for_timeout(300)
    c.ok(page.evaluate("() => window.NurungjiTest.dayOrder()")[0] == "ev", "다시 바꾸고")
    page.click("#dayOrderReset")
    page.wait_for_timeout(350)
    c.ok(page.evaluate("() => window.NurungjiTest.dayOrder()") == DEFAULT_ORDER, "창 안의 [기본 순서로 되돌리기] 버튼")
    c.ok(page.evaluate("() => document.querySelector('#dayOrderNote').textContent").startswith("기본 순서"),
         "안내 문구도 ‘기본 순서’")
    page.click("#dayOrderDone")
    page.wait_for_timeout(300)


def shot_checks(browser, c):
    print("\n· D. 화면 · 스크린샷")
    # 360 폰 — 오늘 버튼(큰 것) + 순서 변경 창 + 바뀐 순서
    ctx = browser.new_context(viewport={"width": 360, "height": 800}, locale="ko-KR", timezone_id="Asia/Seoul")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.set_default_timeout(90000)
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_timeout(1200)
    pg.evaluate("() => window.NurungjiTest.openDay('2026-12-18')")
    pg.wait_for_timeout(800)
    ov = pg.evaluate("""() => {
      const m = document.querySelector('.topbar-actions').getBoundingClientRect();
      const bad = [...document.querySelectorAll('#dayView *')].filter(n => { const r = n.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1); });
      return { over: bad.slice(0, 4).map(n => n.id || n.className || n.tagName), docW: document.documentElement.scrollWidth, vw: window.innerWidth, topRight: m.right };
    }""")
    c.ok(not ov["over"] and ov["docW"] <= ov["vw"], "360px 일간 화면 가로 넘침 없음", str(ov))
    pg.screenshot(path=str(SHOT / "v172_phone360_day_top.png"))
    pg.click("#dayOrderBtn")
    pg.wait_for_timeout(400)
    pg.screenshot(path=str(SHOT / "v172_phone360_order_modal.png"))
    ov2 = pg.evaluate("""() => {
      const sheet = document.querySelector('#dayOrderModal .sheet').getBoundingClientRect();
      const bad = [...document.querySelectorAll('#dayOrderModal *')].filter(n => { const r = n.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1); });
      return { over: bad.slice(0, 4).map(n => n.id || n.className || n.tagName), sheetW: Math.round(sheet.width), vw: window.innerWidth };
    }""")
    c.ok(not ov2["over"], "360px 순서 변경 창 가로 넘침 없음", str(ov2))
    # 순서를 바꿔서 화면에 보이게 — 날씨를 ▼ 한 번(근무현황이 맨 위로), 메모를 ▲ 3번(6번째)
    pg.click('#dayOrderList .do-btn[data-order-key="weather"][data-dir="1"]')
    pg.wait_for_timeout(250)
    for _ in range(3):
        pg.click('#dayOrderList .do-btn[data-order-key="memo"][data-dir="-1"]')
        pg.wait_for_timeout(220)
    pg.click("#dayOrderDone")
    pg.wait_for_timeout(350)
    order = pg.evaluate("() => window.NurungjiTest.dayOrder()")
    vis = pg.evaluate(VIS_ORDER_JS)["visible"]
    c.ok(order == vis and order.index("memo") == 5 and order[0] == "shift",
         "360 폰 — 근무현황이 첫 카드 · 메모를 6번째로 옮긴 차례가 화면과 일치", str(vis))
    pg.screenshot(path=str(SHOT / "v172_phone360_order_changed.png"))
    pg.evaluate("() => { const el = document.querySelector('#dayView [data-field=\"memo\"]'); if (el) el.scrollIntoView({block:'center'}); }")
    pg.wait_for_timeout(350)
    pg.screenshot(path=str(SHOT / "v172_phone360_order_memo.png"))
    pg.close()
    ctx.close()

    # 아이패드 1024 · PC 1440
    for name, vp in (("ipad1024", {"width": 1024, "height": 1366}), ("pc1440", {"width": 1440, "height": 900})):
        ctx = browser.new_context(viewport=vp, locale="ko-KR", timezone_id="Asia/Seoul")
        pg = ctx.new_page()
        e = []
        pg.on("pageerror", lambda x: e.append(str(x)))
        pg.set_default_timeout(90000)
        pg.goto(BASE, wait_until="networkidle")
        pg.wait_for_timeout(1200)
        pg.evaluate("() => window.NurungjiTest.setDayOrder(['weather','shift','ev','meds','mood','meals','memo','account','schedule','journal','photos','draw'])")
        pg.evaluate("() => window.NurungjiTest.openDay('2026-12-18')")
        pg.wait_for_timeout(900)
        vis = pg.evaluate(VIS_ORDER_JS)["visible"]
        c.ok(vis == ["weather", "shift", "ev", "meds", "mood", "meals", "memo", "account", "schedule", "journal", "photos", "draw"],
             "%s — 바꾼 순서가 화면에 반영 (2열 PC 포함)" % name, str(vis))
        ov = pg.evaluate("() => ({ docW: document.documentElement.scrollWidth, vw: window.innerWidth, over: [...document.querySelectorAll('#dayView *')].filter(n => { const r = n.getBoundingClientRect(); return r.width > 0 && (r.right > window.innerWidth + 1 || r.left < -1); }).slice(0,4).map(n => n.className || n.tagName) })")
        c.ok(ov["docW"] <= ov["vw"] and not ov["over"], "%s — 일간 화면 가로 넘침 없음" % name, str(ov))
        pg.screenshot(path=str(SHOT / ("v172_%s_day_order.png" % name)))
        pg.click("#dayOrderBtn")
        pg.wait_for_timeout(450)
        pg.screenshot(path=str(SHOT / ("v172_%s_order_modal.png" % name)))
        pg.click("#dayOrderDone")
        pg.wait_for_timeout(200)
        c.ok(not e, "%s — JS 오류 없음" % name, str(e[:2]))
        pg.close()
        ctx.close()
    c.ok(not errs, "360 폰 — JS 오류 없음", str(errs[:2]))


def main():
    c = Checker()
    static_checks(c)

    print("\n· 빌드 · 서버")
    build_package()
    proc = start_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                      timezone_id="Asia/Seoul")
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.set_default_timeout(90000)
            page.goto(BASE, wait_until="networkidle")
            page.wait_for_timeout(1500)

            today_checks(page, c)
            order_checks(page, c, errs)
            page.close()
            ctx.close()

            shot_checks(browser, c)
            browser.close()
    finally:
        proc.terminate()

    return c.summary()


if __name__ == "__main__":
    sys.exit(main())
