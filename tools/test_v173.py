#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🖥️ v1.7.3 점검 — PC(컴퓨터 모드) 월간 달력 배치 개선

    python3 tools/test_v173.py

확인하는 것
  A. 정적 — 버전 1.7.3 / versionCode 47 / sw 캐시 1.7.3 · docs 사본 일치 · 공개 파일에 비밀값 없음
     · 월간 머리줄(◀ · 12월 2026년 · ▶ 가운데, [이번 달] 오른쪽) · 달 이동 연결
     · 넓은 화면 날짜 줄 한 줄 통합(근무형태·기분·공휴일 → .mo-chead) · maxSched 7
  B. PC(1280×800 · 1440×900) — 날짜 줄이 한 줄 · 공휴일/오늘까지 한 줄 · 일정 7건+더보기 표시
     · 글자가 잘리지 않음 · 빈 칸은 낮게 · 1440×900 에선 한 달 전체가 스크롤 없이 들어옴
  C. 아이패드(1024×768 · 768×1024) — 한 줄(모자라면 깔끔히 줄바꿈) · 넘침 없음 · 일정 7건
  D. 폰(360×800 · 390×844) — 예전 점 표시·이 달 기록 목록·둘째 줄 그대로 · 머리줄 가운데
  E. 달 이동 — ◀ ▶ 로 이전/다음 달 · [이번 달] 오른쪽 표시와 복귀 · 상단 공통 ‹ › 그대로 · 칸 누르면 일간
  F. 스크린샷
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
OUT = ROOT / "preview_run" / "v173"
PKG = OUT / "누룽지 다이어리 PC"
SHOT = OUT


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


SEED = r"""async () => {
  const days = [];
  const put = (ds, obj) => {
    days.push(Object.assign({
      date: ds, weather: null, temp: '', shift: null, mood: '', moods: [], memo: '', schedules: [], photos: [],
      meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
      meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
      shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
      evCharge: '', journal: [], updatedAt: Date.now()
    }, obj));
  };
  put('2026-12-17', { shift: 'vacation', weather: 'cloud', moods: ['walk'],
    schedules: [
      {id:'a1', time:'09:00', title:'노조탄압모임 결 퇴직자 환송회(3명 66년생)'},
      {id:'a2', time:'10:30', title:'AI 경진대회 마감 문서 작성'},
      {id:'a3', time:'12:00', title:'점심 약속 — 정관 파스타'},
      {id:'a4', time:'14:00', title:'병원 정기검진'},
      {id:'a5', time:'16:00', title:'은행 방문'},
      {id:'a6', time:'18:30', title:'가족 저녁'},
      {id:'a7', time:'20:00', title:'산책 30분'},
      {id:'a8', time:'21:30', title:'다이어리 정리'}
    ] });
  put('2026-12-01', { shift: 'morning', weather: 'sunny', moods: ['good'],
    schedules: [{ id: 's1', time: '09:00', title: '주간 편성회의' }, { id: 's2', time: '14:30', title: '중계차 점검' }],
    journal: [{ id: 'j1', time: '18:10', title: '오전 뉴스 조정 완료', text: '' }] });
  put('2026-12-03', { shift: 'afternoon', weather: 'rain', memo: '비 와서 퇴근길 막힘', moods: ['tired'],
    schedules: [{ id: 's3', time: '10:00', title: '기자 회의' }] });
  put('2026-12-05', { shift: 'off', weather: 'cloud', memo: '김장 준비 — 배추 절이기',
    schedules: [{ id: 's4', time: '08:00', title: '김장김치' }] });
  put('2026-12-08', { shift: 'morning', weather: 'snow', moods: ['calm', 'walk'],
    journal: [{ id: 'j2', time: '21:00', title: '정관 산책 30분', text: '' }] });
  put('2026-12-18', { shift: 'morning', weather: 'sunny', moods: ['good'],
    schedules: [{ id: 's6', time: '09:00', title: '오전 근무' }] });
  put('2026-12-25', { shift: 'holiday', weather: 'sunny', moods: ['good'],
    schedules: [{ id: 's5', time: '11:00', title: '성탄 점심' }] });
  await new Promise((res, rej) => {
    const rq = indexedDB.open('nurungji-diary', 3);
    rq.onsuccess = () => {
      const db = rq.result;
      const tx = db.transaction('days', 'readwrite');
      const st = tx.objectStore('days');
      for (const d of days) st.put(d);
      tx.oncomplete = () => { db.close(); res(days.length); };
      tx.onerror = () => rej(tx.error);
    };
    rq.onerror = () => rej(rq.error);
  });
  return days.length;
}"""

CELL_JS = r"""(ds) => {
  const cell = document.querySelector('#monthView .mo-cell[data-date="' + ds + '"]');
  if (!cell) return null;
  const rect = el => { const b = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return { x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom, cy: b.y + b.height / 2,
             fs: parseFloat(cs.fontSize), disp: cs.display }; };
  const head = cell.querySelector('.mo-chead');
  const kids = head ? [...head.children].map(k => ({ cls: String(k.className), txt: k.textContent.trim(), ...rect(k) })) : [];
  const sched = [...cell.querySelectorAll('.mo-sch')].map(e => ({ txt: e.textContent.trim(), ...rect(e) }));
  const jn = [...cell.querySelectorAll('.mo-jn')].map(e => ({ txt: e.textContent.trim(), ...rect(e) }));
  const more = cell.querySelector('.mo-more');
  const cbody = cell.querySelector('.mo-cbody');
  const sub = cell.querySelector('.mo-csub');
  const cellRect = rect(cell);
  return Object.assign({}, cellRect, {
    scrollH: cell.scrollHeight, clientH: cell.clientHeight, scrollW: cell.scrollWidth, clientW: cell.clientWidth,
    head: head ? rect(head) : null,
    headLines: kids.length ? new Set(kids.map(k => Math.round(k.cy / 3))).size : 0,
    kids, sched, jn,
    more: more ? more.textContent.trim() : null,
    dots: cell.querySelectorAll('.mo-dot').length,
    sub: sub ? sub.innerText.replace(/\s+/g, ' ').trim() : null,
    subKids: sub ? [...sub.children].map(k => String(k.className)) : [],
    cbody: cbody ? Object.assign(rect(cbody), { scrollH: cbody.scrollHeight, clientH: cbody.clientHeight }) : null,
    text: cell.innerText.replace(/\s+/g, ' ').trim()
  });
}"""

BAR_JS = r"""() => {
  const rect = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom, center: (b.left + b.right) / 2 }; };
  const bar = document.querySelector('.mo-bar');
  const nav = document.querySelector('.mo-nav');
  const title = document.querySelector('.mo-title');
  const prev = document.querySelector('#moPrevBtn');
  const next = document.querySelector('#moNextBtn');
  const today = document.querySelector('#moTodayBtn');
  const tvis = today && !today.classList.contains('hidden') && getComputedStyle(today).display !== 'none';
  const num = document.querySelector('#moMonthNum');
  const word = document.querySelector('.mo-mword');
  const year = document.querySelector('#moYear');
  return {
    vw: innerWidth, vh: innerHeight, docW: document.documentElement.scrollWidth,
    bar: rect(bar), nav: rect(nav), title: rect(title), prev: rect(prev), next: rect(next),
    prevText: prev ? prev.textContent.trim() : '', nextText: next ? next.textContent.trim() : '',
    today: tvis ? rect(today) : null, todayVisible: !!tvis, todayText: today ? today.textContent.trim() : '',
    titleText: ((num ? num.textContent : '') + (word ? word.textContent : '') + (year ? ' ' + year.textContent : '')).trim(),
    viewsScrollH: document.querySelector('#views').scrollHeight,
    viewsClientH: document.querySelector('#views').clientHeight,
    footBottom: Math.round(document.querySelector('#moFoot').getBoundingClientRect().bottom),
    grid: (() => { const g = document.querySelector('#moGrid'); return g ? rect(g) : null; })(),
    gridCols: (() => { const g = document.querySelector('#moGrid'); return g ? getComputedStyle(g).gridTemplateColumns.split(' ').length : 0; })(),
    month: window.NurungjiTest.monthState()
  };
}"""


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

    c.ok('APP_VERSION = "1.7.3"' in srv, "server.py 버전 1.7.3")
    c.ok("const VERSION = '1.7.3';" in sync, "sync.js 버전 1.7.3")
    c.ok('VERSION = "1.7.3"' in bpc, "build_pc.py 버전 1.7.3")
    c.ok('versionName = "1.7.3"' in gradle and "versionCode = 47" in gradle,
         "앱 versionName 1.7.3 · versionCode 47")
    c.ok("?v=1.7.3" in idx and "?v=1.7.2" not in idx, "index.html 자산 버전 1.7.3")
    c.ok("nurungji-diary-1.7.3" in sw, "sw.js 캐시 1.7.3")
    c.ok("return v || '1.7.3'" in app and "return '1.7.3'" in app, "app.js 기본 버전 1.7.3")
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

    # 월간 머리줄 — 가운데 ◀ 12월 2026년 ▶ + 오른쪽 [이번 달]
    c.ok('class="mo-bar"' in idx and 'id="moNav"' in idx and 'class="mo-nav"' in idx, "index.html 월간 머리줄 · 가운데 묶음(.mo-nav)")
    c.ok('id="moPrevBtn"' in idx and "◀" in idx and 'aria-label="이전 달"' in idx, "이전 달 ◀ 버튼(#moPrevBtn)")
    c.ok('id="moNextBtn"' in idx and "▶" in idx and 'aria-label="다음 달"' in idx, "다음 달 ▶ 버튼(#moNextBtn)")
    c.ok('id="moMonthNum"' in idx and 'id="moYear"' in idx and "2026년" in idx, "월 표시 요소 그대로(12월 2026년)")
    c.ok('class="mo-side"' in idx and 'class="mo-side mo-side-r"' in idx and 'id="moTodayBtn"' in idx,
         "양옆 균형 칸(.mo-side) · [이번 달] 버튼 오른쪽")
    v173 = css[css.find("v1.7.3"):] if "v1.7.3" in css else ""
    c.ok("v1.7.3" in css and ".mo-bar{display:grid;grid-template-columns:1fr auto 1fr" in v173,
         "v1.7.3 CSS — .mo-bar 가운데 정렬 그리드(1fr auto 1fr)")
    c.ok(".mo-nav{" in v173 and ".mo-step{" in v173, "v1.7.3 CSS — .mo-nav · .mo-step")
    c.ok(".mo-chead{flex-wrap:wrap" in v173 and ".mo-chead .mo-sh{" in v173 and ".mo-chead .mo-mood{" in v173
         and ".mo-chead .mo-hol{" in v173, "v1.7.3 CSS — .mo-chead 한 줄 통합 + 줄바꿈 대비")
    c.ok(".mo-chead .mo-today{" in v173, "v1.7.3 CSS — 오늘 배지도 날짜 줄 안에")
    c.ok("!compact ? sub.join('') : ''" in app, "app.js — 넓은 화면(!compact)은 근무형태·기분·공휴일을 .mo-chead 안으로")
    c.ok("if (compact && sub.length) parts.push('<div class=\"mo-csub\">'" in app,
         "app.js — 폰(compact)은 .mo-csub 둘째 줄 그대로")
    c.ok("sub.push(`<span class=\"mo-sh" in app and "sub.push(`<span class=\"mo-mood" in app and "sub.push(`<span class=\"mo-hol" in app,
         "app.js — sub 항목(근무형태·기분·공휴일)")
    c.ok("maxSched: narrow ? 2 : 7" in app, "app.js — 넓은 화면 maxSched 7건")
    c.ok("const moPrev = $('#moPrevBtn')" in app and "monthStep(-1)" in app, "#moPrevBtn → monthStep(-1) 연결")
    c.ok("const moNext = $('#moNextBtn')" in app and "monthStep(1)" in app, "#moNextBtn → monthStep(1) 연결")
    c.ok("if (state.view === 'month') { monthStep(-1); return; }" in app
         and "if (state.view === 'month') { monthStep(1); return; }" in app,
         "상단 공통 ‹ › (navPrev/navNext) 월간 이동 유지")
    c.ok("String(first.getFullYear()) + '년'" in app, "app.js — 연도 표시 '2026년'")
    c.ok("id=\"monthView\"" in idx and "mo-grid" in idx and "mo-agenda" in idx, "월간 화면 구조(격자·이 달 기록) 유지")
    # 넓은 화면 칸 최소 높이·간격 다듬음
    c.ok("min-height:104px" in v173 and ".mo-grid{gap:9px}" in v173, "v1.7.3 CSS — 넓은 화면 칸 최소 높이·간격")
    c.ok("max-width:559px" in css and ".mo-agenda{display:flex}" in css, "폰 좁은 화면 규칙 유지")


def open_month(browser, w, h, shot_name=None, sc=1):
    ctx = browser.new_context(viewport={"width": w, "height": h}, locale="ko-KR", timezone_id="Asia/Seoul",
                              device_scale_factor=sc)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.set_default_timeout(90000)
    pg.goto(BASE, wait_until="networkidle")
    pg.wait_for_timeout(1200)
    pg.evaluate(SEED)
    pg.click('.tab[data-view="month"]')
    pg.wait_for_timeout(900)
    pg.evaluate("() => window.NurungjiTest.monthGo('2026-12')")
    pg.wait_for_timeout(700)
    if shot_name:
        pg.screenshot(path=str(SHOT / shot_name))
    return ctx, pg, errs


def line_check(cell, label):
    """날짜 줄이 한 줄인지 — 자식들의 세로 가운데가 모두 같은 높이인지로 본다"""
    if not cell or not cell.get("kids"):
        return False, "no kids"
    cys = [k["cy"] for k in cell["kids"]]
    spread = max(cys) - min(cys)
    return spread <= 3.0 and cell["head"]["h"] <= 32, "spread=%.1f headH=%.1f" % (spread, cell["head"]["h"])


def no_overflow_in_cell(cell):
    if not cell:
        return False, "no cell"
    kids = cell.get("kids") or []
    over_r = [k["cls"] for k in kids if k["right"] > cell["right"] - 2 + 0.5]
    over_b = [k["cls"] for k in kids if k["bottom"] > cell["bottom"] - 2 + 0.5]
    ok = (cell["scrollW"] <= cell["clientW"] + 1 and cell["scrollH"] <= cell["clientH"] + 1
          and not over_r and not over_b)
    return ok, "scrollW=%d/%d scrollH=%d/%d right=%s bottom=%s" % (
        cell["scrollW"], cell["clientW"], cell["scrollH"], cell["clientH"], over_r, over_b)


def wide_checks(browser, c):
    print("\n· B. PC 넓은 화면 (1280×800 · 1440×900)")
    for name, w, h in (("pc1280", 1280, 800), ("pc1440", 1440, 900)):
        ctx, pg, errs = open_month(browser, w, h)
        bar = pg.evaluate(BAR_JS)
        c.ok(bar["docW"] <= bar["vw"], "%s — 가로 넘침 없음" % name, "docW=%d vw=%d" % (bar["docW"], bar["vw"]))
        c.ok(bar["titleText"] == "12월 2026년", "%s — 머리글 '12월 2026년'" % name, bar["titleText"])
        c.ok(abs(bar["nav"]["center"] - bar["bar"]["center"]) <= 1.0,
             "%s — ◀ 제목 ▶ 묶음이 머리줄 한가운데 (%.1f vs %.1f)" % (name, bar["nav"]["center"], bar["bar"]["center"]))
        c.ok(abs(bar["title"]["center"] - bar["bar"]["center"]) <= 1.0,
             "%s — '12월 2026년' 글자가 한가운데 (%.1f vs %.1f)" % (name, bar["title"]["center"], bar["bar"]["center"]))
        c.ok(bar["prev"] and bar["next"] and bar["prev"]["right"] <= bar["title"]["x"] + 0.5
             and bar["next"]["x"] >= bar["title"]["right"] - 0.5,
             "%s — ◀ 가 제목 왼쪽 · ▶ 가 제목 오른쪽" % name, json.dumps([bar["prev"], bar["title"], bar["next"]]))
        c.ok(bar["prevText"] == "◀" and bar["nextText"] == "▶", "%s — 버튼 글자 ◀ ▶" % name)
        c.ok(bar["prev"]["w"] >= 34 and bar["prev"]["h"] >= 34 and bar["next"]["w"] >= 34 and bar["next"]["h"] >= 34,
             "%s — ◀ ▶ 버튼 크기 %.0f×%.0f (누르기 편하게)" % (name, bar["prev"]["w"], bar["prev"]["h"]))

        # 17일 — 근무형태(휴가) · 기분(🚶) · 날씨가 날짜와 한 줄
        cell17 = pg.evaluate(CELL_JS, "2026-12-17")
        ok_line, det = line_check(cell17, "17")
        c.ok(ok_line, "%s — 17일 날짜 줄이 한 줄 (날짜·요일·날씨·근무형태·기분)" % name, det)
        cls17 = [k["cls"] for k in cell17["kids"]]
        c.ok(cell17["sub"] is None and not cell17["subKids"],
             "%s — 17일 칸에 둘째 줄(.mo-csub)이 없다" % name, str(cell17["sub"]))
        c.ok(any("mo-sh vacation" in x for x in cls17) and any("mo-mood" in x for x in cls17),
             "%s — 근무형태(.mo-sh)·기분(.mo-mood)이 .mo-chead 안에 있다" % name, str(cls17))
        c.ok(cls17.index(next(x for x in cls17 if "mo-sh" in x)) < cls17.index(next(x for x in cls17 if "mo-mood" in x)),
             "%s — 순서: 날짜 · 요일 · 날씨 → 근무형태 → 기분" % name, str(cls17))
        c.ok("휴가" in cell17["text"] and "🚶" in cell17["text"] and "17" in cell17["text"] and "목" in cell17["text"],
             "%s — 17일 칸 글자에 날짜·요일·휴가·기분이 보인다" % name, cell17["text"][:60])
        c.ok(len(cell17["sched"]) == 7, "%s — 17일 일정 7건 표시 (maxSched 7)" % name, str(len(cell17["sched"])))
        c.ok(cell17["more"] == "일정 +1", "%s — 남은 일정은 '일정 +1'" % name, str(cell17["more"]))
        c.ok(cell17["sched"][0]["txt"].startswith("09:00") and "노조탄압모임" in cell17["sched"][0]["txt"]
             and cell17["sched"][6]["txt"].startswith("20:00"),
             "%s — 일정이 시간 순서대로 7건 (09:00 … 20:00)" % name,
             str([s["txt"][:12] for s in cell17["sched"]]))
        ok_ov, det = no_overflow_in_cell(cell17)
        c.ok(ok_ov, "%s — 17일 칸 내용이 잘리지 않는다" % name, det)
        c.ok(cell17["cbody"]["scrollH"] <= cell17["cbody"]["clientH"] + 1,
             "%s — 일정 목록이 칸 안에 다 들어간다" % name, "%s/%s" % (cell17["cbody"]["scrollH"], cell17["cbody"]["clientH"]))
        c.ok(cell17["sched"][-1]["bottom"] <= cell17["bottom"] + 0.5, "%s — 마지막 일정 줄이 칸 밖으로 안 나간다" % name)

        # 18일(오늘) — 오늘 배지까지 한 줄
        cell18 = pg.evaluate(CELL_JS, "2026-12-18")
        ok18, det18 = line_check(cell18, "18")
        c.ok(ok18, "%s — 18일(오늘)도 오늘 배지까지 한 줄" % name, det18)
        c.ok(any("mo-today" in k["cls"] for k in cell18["kids"]) and "오늘" in cell18["text"],
             "%s — 18일 칸에 '오늘' 배지" % name, str([k["cls"] for k in cell18["kids"]]))

        # 25일(공휴일) — 공휴일 이름까지 한 줄
        cell25 = pg.evaluate(CELL_JS, "2026-12-25")
        ok25, det25 = line_check(cell25, "25")
        c.ok(ok25, "%s — 25일(성탄절)도 공휴일까지 한 줄" % name, det25)
        c.ok(any("mo-hol" in k["cls"] for k in cell25["kids"]) and "성탄절" in cell25["text"],
             "%s — 25일 칸에 공휴일 '성탄절'" % name, cell25["text"][:60])

        # 1일 — 일정 2 + 일지 1
        cell01 = pg.evaluate(CELL_JS, "2026-12-01")
        c.ok(len(cell01["sched"]) == 2 and len(cell01["jn"]) == 1 and "오전 뉴스" in cell01["text"],
             "%s — 1일 칸에 일정 2건 + 일지 1건" % name, cell01["text"][:80])

        # 빈 날은 낮게 — 일정 많은 날은 내용만큼 높게
        empty = pg.evaluate(CELL_JS, "2026-12-29")
        c.ok(empty["h"] <= 120 and cell17["h"] >= empty["h"] + 60,
             "%s — 빈 날 칸 %.0fpx · 일정 많은 17일 칸 %.0fpx (내용만큼 커짐)" % (name, empty["h"], cell17["h"]),
             "%s / %s" % (empty["h"], cell17["h"]))

        if name == "pc1440":
            c.ok(bar["viewsScrollH"] <= bar["viewsClientH"] + 1 and bar["footBottom"] <= h,
                 "%s — 한 달 전체가 스크롤 없이 창 안에 들어온다" % name,
                 "scrollH=%d clientH=%d footBottom=%d vh=%d" % (bar["viewsScrollH"], bar["viewsClientH"], bar["footBottom"], h))

        # 달 이동 — ◀ ▶ · 이번 달 · 상단 ‹ ›
        pg.click("#moPrevBtn")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2026-11'", timeout=8000)
        c.ok(pg.evaluate("() => window.NurungjiTest.monthState().first") == "2026-11", "%s — ◀ 누르면 이전 달(2026-11)" % name)
        bar2 = pg.evaluate(BAR_JS)
        c.ok(bar2["todayVisible"] and bar2["today"] is not None,
             "%s — 이번 달이 아니면 [이번 달] 버튼이 보인다" % name, str(bar2["today"]))
        c.ok(bar2["today"] and bar2["today"]["right"] <= bar2["bar"]["right"] + 0.5
             and bar2["today"]["x"] >= bar2["nav"]["right"] and bar2["today"]["center"] > bar2["bar"]["center"],
             "%s — [이번 달] 은 오른쪽에 있고 가운데 묶음과 겹치지 않는다" % name, json.dumps(bar2["today"]))
        c.ok(abs(bar2["title"]["center"] - bar2["bar"]["center"]) <= 1.0,
             "%s — [이번 달] 이 보여도 가운데 정렬 유지" % name)
        pg.click("#moNextBtn")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2026-12'", timeout=8000)
        c.ok(pg.evaluate("() => window.NurungjiTest.monthState().first") == "2026-12", "%s — ▶ 누르면 다음 달(2026-12)" % name)
        pg.click("#moNextBtn")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2027-01' && document.querySelector('#moYear').textContent === '2027년'", timeout=8000)
        c.ok(pg.evaluate("() => window.NurungjiTest.monthState().first") == "2027-01", "%s — ▶ 두 번 → 2027-01" % name)
        c.ok(pg.evaluate("() => document.querySelector('#moMonthNum').textContent") == "1"
             and pg.evaluate("() => document.querySelector('#moYear').textContent") == "2027년",
             "%s — 2027년 1월 로 표시" % name)
        pg.click("#moTodayBtn")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2026-12' && document.querySelector('#moTodayBtn').classList.contains('hidden')", timeout=8000)
        c.ok(pg.evaluate("() => window.NurungjiTest.monthState().first") == "2026-12", "%s — [이번 달] 누르면 이번 달로" % name)
        c.ok(pg.evaluate("() => document.querySelector('#moTodayBtn').classList.contains('hidden')"),
             "%s — 이번 달이면 [이번 달] 버튼 숨김" % name)
        pg.click("#navNext")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2027-01'", timeout=8000)
        c.ok(True, "%s — 상단 공통 › 로도 다음 달" % name)
        pg.click("#navPrev")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2026-12'", timeout=8000)
        c.ok(True, "%s — 상단 공통 ‹ 로도 이전 달" % name)

        # 칸을 누르면 그날 일간으로
        pg.click('#monthView .mo-cell[data-date="2026-12-17"]')
        pg.wait_for_timeout(700)
        dbg = pg.evaluate("() => window.NurungjiTest.debugState()")
        c.ok(dbg["view"] == "day" and dbg["day"] == "2026-12-17", "%s — 칸을 누르면 그날 일간으로" % name, str(dbg))
        c.ok(not errs, "%s — 화면 오류 없음" % name, str(errs[:2]))
        pg.close()
        ctx.close()


def mid_checks(browser, c):
    print("\n· C. 아이패드·태블릿 폭 (1024×768 · 768×1024)")
    for name, w, h in (("ipad1024", 1024, 768), ("ipad768", 768, 1024)):
        ctx, pg, errs = open_month(browser, w, h)
        bar = pg.evaluate(BAR_JS)
        c.ok(bar["docW"] <= bar["vw"], "%s — 가로 넘침 없음" % name, "docW=%d vw=%d" % (bar["docW"], bar["vw"]))
        c.ok(abs(bar["title"]["center"] - bar["bar"]["center"]) <= 1.0,
             "%s — '12월 2026년' 가운데 정렬" % name, "%.1f vs %.1f" % (bar["title"]["center"], bar["bar"]["center"]))
        c.ok(bar["titleText"] == "12월 2026년", "%s — 머리글 '12월 2026년'" % name, bar["titleText"])
        cell17 = pg.evaluate(CELL_JS, "2026-12-17")
        if name == "ipad1024":
            ok_line, det = line_check(cell17, "17")
            c.ok(ok_line, "%s — 17일 날짜 줄 한 줄" % name, det)
        c.ok(cell17["sub"] is None, "%s — 17일 칸에 .mo-csub 없음" % name, str(cell17["sub"]))
        c.ok(len(cell17["sched"]) == 7 and cell17["more"] == "일정 +1",
             "%s — 17일 일정 7건 + '일정 +1'" % name, "%s / %s" % (len(cell17["sched"]), cell17["more"]))
        ok_ov, det = no_overflow_in_cell(cell17)
        c.ok(ok_ov, "%s — 17일 칸 넘침·잘림 없음" % name, det)
        for ds in ("2026-12-18", "2026-12-25", "2026-12-08"):
            cell = pg.evaluate(CELL_JS, ds)
            ok_ov, det = no_overflow_in_cell(cell)
            c.ok(ok_ov, "%s — %s 칸 넘침·잘림 없음 (날짜 줄이 모자라면 깔끔히 줄바꿈)" % (name, ds), det)
            c.ok(cell["head"]["h"] <= 60, "%s — %s 날짜 줄 높이 %.0fpx (최대 두 줄)" % (name, ds, cell["head"]["h"]))
        c.ok(not errs, "%s — 화면 오류 없음" % name, str(errs[:2]))
        pg.close()
        ctx.close()


def mobile_checks(browser, c):
    print("\n· D. 폰 좁은 화면 (360×800 · 390×844) — 예전 모습 그대로")
    for name, w, h in (("phone360", 360, 800), ("phone390", 390, 844)):
        ctx, pg, errs = open_month(browser, w, h)
        bar = pg.evaluate(BAR_JS)
        c.ok(bar["docW"] <= bar["vw"], "%s — 가로 넘침 없음" % name, "docW=%d vw=%d" % (bar["docW"], bar["vw"]))
        c.ok(abs(bar["title"]["center"] - bar["bar"]["center"]) <= 1.0,
             "%s — 월간 머리줄 가운데 정렬" % name, "%.1f vs %.1f" % (bar["title"]["center"], bar["bar"]["center"]))
        c.ok(bar["prev"] and bar["next"] and bar["prev"]["right"] <= bar["title"]["x"] + 0.5
             and bar["next"]["x"] >= bar["title"]["right"] - 0.5,
             "%s — ◀ 제목 ▶ 한 줄에 겹침 없음" % name, json.dumps([bar["prev"], bar["title"], bar["next"]]))
        cell17 = pg.evaluate(CELL_JS, "2026-12-17")
        c.ok(cell17["sched"] == [] and cell17["cbody"] and cell17["dots"] >= 1,
             "%s — 17일 칸은 점 표시 (일정 글자 없음)" % name,
             "sched=%d dots=%d" % (len(cell17["sched"]), cell17["dots"]))
        c.ok(cell17["sub"] is not None and "휴가" in cell17["sub"] and "🚶" in cell17["sub"],
             "%s — 17일 칸 둘째 줄에 근무형태·기분 (폰 방식 유지)" % name, str(cell17["sub"]))
        c.ok(not any("mo-sh" in k["cls"] for k in cell17["kids"]),
             "%s — 폰의 날짜 줄(.mo-chead)에는 근무형태가 없다" % name, str([k["cls"] for k in cell17["kids"]]))
        c.ok(cell17["head"]["h"] <= 22, "%s — 폰 날짜 줄 높이 %.0fpx" % (name, cell17["head"]["h"]))
        # 이 달 기록 목록
        ag = pg.evaluate("""() => ({
          n: document.querySelectorAll('#monthView .mo-ag').length,
          txt: (document.querySelector('#monthView .moAgenda') || document.querySelector('#monthView')).innerText
        })""")
        c.ok(ag["n"] >= 6 and "노조탄압모임" in ag["txt"] and "+7" in ag["txt"],
             "%s — 이 달 기록 목록에 17일 일정과 '+7'" % name, "n=%d" % ag["n"])
        # 머리줄 ◀ ▶ 동작
        pg.click("#moNextBtn")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2027-01'", timeout=8000)
        c.ok(pg.evaluate("() => window.NurungjiTest.monthState().first") == "2027-01", "%s — 폰에서도 ▶ 다음 달" % name)
        bar2 = pg.evaluate(BAR_JS)
        c.ok(bar2["todayVisible"] and bar2["today"] and bar2["today"]["x"] >= bar2["nav"]["right"] - 0.5
             and bar2["today"]["right"] <= bar2["bar"]["right"] + 0.5
             and bar2["docW"] <= bar2["vw"],
             "%s — [이번 달] 이 나와도 겹침·넘침 없음" % name, json.dumps(bar2["today"]))
        pg.click("#moPrevBtn")
        pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2026-12'", timeout=8000)
        c.ok(pg.evaluate("() => window.NurungjiTest.monthState().first") == "2026-12", "%s — 폰에서도 ◀ 이전 달" % name)
        c.ok(not errs, "%s — 화면 오류 없음" % name, str(errs[:2]))
        pg.close()
        ctx.close()


def shot_checks(browser, c):
    print("\n· F. 스크린샷")
    shots = [
        ("v173_pc1440_month.png", 1440, 900),
        ("v173_pc1280_month.png", 1280, 800),
        ("v173_ipad1024_month.png", 1024, 768),
        ("v173_ipad768_month.png", 768, 1024),
        ("v173_phone390_month.png", 390, 844),
        ("v173_phone360_month.png", 360, 800),
    ]
    for fname, w, h in shots:
        ctx, pg, errs = open_month(browser, w, h, shot_name=fname)
        c.ok((SHOT / fname).exists() and (SHOT / fname).stat().st_size > 8000, "스크린샷 %s" % fname)
        # 다음 달(이번 달 버튼이 보이는 모습)도 한 장
        if fname == "v173_pc1440_month.png":
            pg.click("#moPrevBtn")
            pg.wait_for_function("() => window.NurungjiTest.monthState().first === '2026-11'", timeout=8000)
            pg.wait_for_timeout(400)
            pg.screenshot(path=str(SHOT / "v173_pc1440_month_prev.png"))
            c.ok((SHOT / "v173_pc1440_month_prev.png").exists(), "스크린샷 v173_pc1440_month_prev.png (이번 달 버튼 보임)")
        pg.close()
        ctx.close()


def main():
    c = Checker()
    static_checks(c)

    print("\n· 빌드 · 서버")
    build_package()
    proc = start_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            wide_checks(browser, c)
            mid_checks(browser, c)
            mobile_checks(browser, c)
            shot_checks(browser, c)
            browser.close()
    finally:
        proc.terminate()

    return c.summary()


if __name__ == "__main__":
    sys.exit(main())
