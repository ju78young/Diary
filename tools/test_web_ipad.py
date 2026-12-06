#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📱 아이패드 웹(PWA) 화면 점검 — Playwright · 768×1024 · 1024×1366

    python3 tools/test_web_ipad.py

확인하는 것 (v1.5.0 · v1.5.1)
  1. 웹 판으로 열린다 — 주소가 localhost 가 아니면 NurungjiSync.platform = 'web',
     body.web-mode, 설정의 폰 전용 '구글 계정 연결' 카드는 숨고 동기화 카드는 웹 모양
  2. PWA 준비물 — manifest.webmanifest · apple-touch-icon · 홈 화면 메타태그 · sw.js
  3. 화면 — 가로 넘침 없음, 상단 바·버튼이 손가락 크기, 주간 종이 폭 900px 과 확대,
     설정 창이 화면 안에 들어옴
  4. 일간·주간·목록·월별 메모 네 화면이 아이패드 크기에서 넘치지 않는다
  5. (v1.5.1) 기준점은 폰 — 폰 360 · 아이패드 768·1024·1366 · PC 1920 에서 주간 종이의
     배치 폭이 똑같고, 같은 날의 줄 수·사진 자리·계좌 카드 좌표가 같은 비율로 겹친다.
     사진 배치 중과 PDF(인쇄 장)도 같은 자리다.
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
SHOT = ROOT / "preview_run" / "web"
PORT = 8961
HOST = "diary.test"
BASE = "http://%s:%d/" % (HOST, PORT)

sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402
from test_week_v141 import EXTRA_SEED  # noqa: E402


class Checker:
    def __init__(self):
        self.fail = []

    def ok(self, cond, name, detail=""):
        print(("  ✓ " if cond else "  ✗ ") + name + ("" if cond else "  — %s" % (detail,)))
        if not cond:
            self.fail.append(name)

    def done(self):
        print()
        if self.fail:
            print("실패 %d건: %s" % (len(self.fail), ", ".join(self.fail)))
            return 1
        print("모두 통과")
        return 0


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


STATE_JS = r"""() => {
  const q = s => document.querySelector(s);
  const rect = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)}; };
  const paper = q('#wdPage');
  const scroll = q('#wdScroll');
  return {
    platform: window.NurungjiSync ? window.NurungjiSync.platform : '',
    bodyClass: document.body.className,
    appInfo: (q('#appInfo') || {}).textContent || '',
    vw: window.innerWidth, vh: window.innerHeight,
    sw: document.documentElement.scrollWidth,
    paper: rect(paper), paperW: paper ? Math.round(paper.getBoundingClientRect().width) : 0,
    scrollW: scroll ? scroll.scrollWidth : 0, clientW: scroll ? scroll.clientWidth : 0,
    zoomLabel: (q('#wzLabel') || {}).textContent || '',
    chips: Array.from(document.querySelectorAll('.topbar-actions .chip')).map(c => ({
      t: c.textContent.trim(), h: Math.round(c.getBoundingClientRect().height),
      x: Math.round(c.getBoundingClientRect().x), w: Math.round(c.getBoundingClientRect().width)})),
    tabs: Array.from(document.querySelectorAll('.tabs .tab')).map(t => Math.round(t.getBoundingClientRect().height)),
    hasSyncCard: !!q('#sectSync'),
    hasSecretField: !!q('#syncClientSecret'),
    hasRedirect: !!q('#webRedirectUri'),
    hasScope: !!q('#syncWebScope'),
    googleVisible: (() => { const g = q('.sect-google'); if (!g) return null;
      return getComputedStyle(g).display !== 'none'; })(),
    syncTitle: (q('#sectSync .sect-title') || {}).textContent || '',
    syncedText: (q('#syncState') || {}).textContent || '',
    connectBtn: (q('#syncConnect') || {}).textContent || ''
  };
}"""

GEOM_JS = r"""() => {
  const paper = document.querySelector('#wdPage');
  const pr = paper.getBoundingClientRect();
  const rel = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x:+((b.x-pr.x)/pr.width).toFixed(4), y:+((b.y-pr.y)/pr.width).toFixed(4),
             w:+(b.width/pr.width).toFixed(4), h:+(b.height/pr.width).toFixed(4) }; };
  const lines = el => { if (!el) return 0; let n = 0, last = null;
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let t;
    while ((t = w.nextNode())) { if (!t.textContent.trim()) continue;
      const r = document.createRange();
      for (let i = 0; i < t.textContent.length; i++) {
        r.setStart(t, i); r.setEnd(t, i + 1); const b = r.getBoundingClientRect();
        if (!b.width && !b.height) continue;
        const top = Math.round(b.top * 10) / 10;
        if (last === null || Math.abs(last - top) > 1.5) { n++; last = top; }
      } }
    return n; };
  const days = ['2026-11-29','2026-11-30','2026-12-01','2026-12-03','2026-12-05'];
  const scaleOf = el => { const m = (getComputedStyle(el).transform || '').match(/matrix\(([^)]+)\)/);
    if (!m) return 1; const a = parseFloat(m[1].split(',')[0]); return isFinite(a) ? +a.toFixed(4) : 1; };
  const out = { layoutW: Math.round(paper.offsetWidth), layoutH: Math.round(paper.offsetHeight),
                displayW: Math.round(pr.width), scale: scaleOf(paper),
                cells: {} };
  for (const ds of days) {
    const c = document.querySelector('.wd-cell.wd-day[data-date="' + ds + '"]');
    if (!c) continue;
    const acc = c.querySelector('.accq');
    out.cells[ds] = {
      cell: rel(c), lines: lines(c.querySelector('.wd-dinner')),
      inner: rel(c.querySelector('.wd-dinner')), ph: rel(c.querySelector('.wd-ph')),
      acc: rel(acc), dbody: rel(c.querySelector('.wd-dbody')),
      fs: acc ? Array.from(acc.querySelectorAll('.accq-v,.accq-s'))
        .map(e => +parseFloat(getComputedStyle(e).fontSize).toFixed(2)) : []
    };
  }
  return out;
}"""

PDF_GEOM_JS = r"""() => {
  const page = document.querySelector('#yearPrint .year-page');
  if (!page) return null;
  const pr = page.getBoundingClientRect();
  const days = ['2026-11-29','2026-11-30','2026-12-01','2026-12-03','2026-12-05'];
  const out = { pageW: Math.round(pr.width), cells: {} };
  for (const ds of days) {
    const c = page.querySelector('.yw-day[data-date="' + ds + '"]');
    if (!c) continue;
    const cr = c.getBoundingClientRect();
    const frac = el => { if (!el) return null; const b = el.getBoundingClientRect();
      return { y: +((b.y - cr.y) / cr.height).toFixed(4),
               bottom: +((b.bottom - cr.y) / cr.height).toFixed(4),
               h: +(b.height / cr.height).toFixed(4) }; };
    out.cells[ds] = { ph: (() => { const p = c.querySelector('.yw-ph'); if (!p) return null;
                        const b = p.getBoundingClientRect();
                        return { y: +((b.y - cr.y) / cr.height).toFixed(4),
                                 bottom: +((b.bottom - cr.y) / cr.height).toFixed(4),
                                 x: +((b.x - cr.x) / cr.width).toFixed(4),
                                 w: +(b.width / cr.width).toFixed(4),
                                 h: +(b.height / cr.height).toFixed(4) }; })(),
                      acc: frac(c.querySelector('.yw-acc-line')),
                      dbody: frac(c.querySelector('.yw-dbody')) };
  }
  return out;
}"""


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(parents=True, exist_ok=True)
    c = Checker()
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--host-resolver-rules=MAP %s 127.0.0.1" % HOST])

            # ---- 1. 웹 판으로 열리는가 (아이패드 10.9 세로 768×1024) ----
            print("\n1. 아이패드 세로 768×1024")
            ctx = browser.new_context(viewport={"width": 768, "height": 1024}, device_scale_factor=2,
                                      has_touch=True)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(FIXED_DATE)
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(SEED)
            page.evaluate(EXTRA_SEED)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)

            m = page.evaluate(STATE_JS)
            c.ok(m["platform"] == "web", "웹 판으로 인식 (platform=web)", m["platform"])
            c.ok("web-mode" in m["bodyClass"], "body 에 web-mode 클래스", m["bodyClass"])
            c.ok("아이패드·웹" in m["appInfo"], "설정 앱 정보가 '아이패드·웹'", m["appInfo"])
            c.ok(m["sw"] <= m["vw"] + 1, "가로로 넘치지 않는다", "scrollWidth=%s vw=%s" % (m["sw"], m["vw"]))
            c.ok(abs(m["paperW"] - 900) <= 8, "주간 종이 폭 900px", "paperW=%s" % m["paperW"])
            c.ok(m["scrollW"] > m["clientW"] + 100, "화면보다 넓어 좌우로 밀어 본다",
                 "scrollW=%s clientW=%s" % (m["scrollW"], m["clientW"]))
            c.ok(all(ch["h"] >= 34 for ch in m["chips"]), "상단 버튼 높이 34px 이상",
                 str([(ch["t"], ch["h"]) for ch in m["chips"]]))
            c.ok(all(h >= 34 for h in m["tabs"]), "탭 높이 34px 이상", str(m["tabs"]))
            c.ok(not errors, "스크립트 오류 없음", str(errors[:2]))
            page.screenshot(path=str(SHOT / "ipad_768_week.png"))

            # 확대·축소 — 종이 크기가 따라온다
            page.evaluate("() => document.querySelector('#wzIn').click()")
            page.wait_for_timeout(450)
            big = page.evaluate(STATE_JS)
            c.ok(big["paperW"] > m["paperW"] + 100, "확대 ＋ 로 종이가 커진다",
                 "%s → %s" % (m["paperW"], big["paperW"]))
            page.evaluate("() => document.querySelector('#wzOut').click()")
            page.wait_for_timeout(400)
            back = page.evaluate(STATE_JS)
            c.ok(abs(back["paperW"] - m["paperW"]) <= 10, "－ 로 원래 배율로 돌아온다",
                 "%s → %s" % (big["paperW"], back["paperW"]))

            # 설정 창 — 웹 모양 동기화 카드 + 폰 전용 카드 숨김 + 화면 안에 들어옴
            print("\n2. 설정 창(백업 · 동기화)")
            page.evaluate("() => document.querySelector('#settingsBtn').click()")
            page.wait_for_timeout(700)
            s = page.evaluate(STATE_JS)
            c.ok(s["hasSyncCard"], "동기화 카드가 있다")
            c.ok(s["syncTitle"].find("아이패드") >= 0, "카드 제목이 '아이패드 ↔ 폰 · PC 동기화'", s["syncTitle"])
            c.ok(not s["hasSecretField"], "웹에는 클라이언트 보안 비밀 칸이 없다")
            c.ok(s["hasRedirect"], "승인된 리디렉션 URI 안내가 있다")
            c.ok(s["hasScope"], "드라이브 권한 선택이 있다")
            c.ok(s["googleVisible"] is False, "폰 전용 '구글 계정 연결' 카드는 숨겨진다", str(s["googleVisible"]))
            c.ok("승인" in s["connectBtn"], "연결 단추가 '연결 (구글 승인)'", s["connectBtn"])
            box = page.evaluate(r"""() => {
              const sheet = document.querySelector('#settingsModal .sheet');
              const b = sheet.getBoundingClientRect();
              const card = document.querySelector('#sectSync');
              if (card) card.scrollIntoView({block: 'center'});
              const cb = card ? card.getBoundingClientRect() : null;
              return {sheet: {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)},
                      vw: innerWidth, vh: innerHeight,
                      cardW: cb ? Math.round(cb.width) : 0, cardLeft: cb ? Math.round(cb.x) : 0};
            }""")
            c.ok(box["sheet"]["w"] <= box["vw"] and box["sheet"]["h"] <= box["vh"] + 1,
                 "설정 창이 화면 안에 들어온다", json.dumps(box, ensure_ascii=False))
            c.ok(box["cardLeft"] >= 0 and box["cardLeft"] + box["cardW"] <= box["vw"],
                 "동기화 카드가 화면 폭을 넘지 않는다", json.dumps(box, ensure_ascii=False))
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "ipad_768_settings.png"))
            page.evaluate("() => document.querySelector('#settingsModal [data-close]').click()")
            page.wait_for_timeout(400)

            # ---- 3. 화면 넷이 넘치지 않는가 ----
            print("\n3. 일간·주간 목록·월별 메모")
            page.evaluate("() => document.querySelector('.tab[data-view=\"day\"]').click()")
            page.wait_for_timeout(600)
            day = page.evaluate(STATE_JS)
            c.ok(day["sw"] <= day["vw"] + 1, "일간 화면 가로 넘침 없음", "sw=%s vw=%s" % (day["sw"], day["vw"]))
            page.screenshot(path=str(SHOT / "ipad_768_day.png"))
            page.evaluate("() => document.querySelector('.tab[data-view=\"week\"]').click()")
            page.wait_for_timeout(400)
            page.evaluate("() => document.querySelector('.seg-btn[data-weekmode=\"list\"]').click()")
            page.wait_for_timeout(500)
            lst = page.evaluate(STATE_JS)
            c.ok(lst["sw"] <= lst["vw"] + 1, "목록 보기 가로 넘침 없음", "sw=%s vw=%s" % (lst["sw"], lst["vw"]))
            page.screenshot(path=str(SHOT / "ipad_768_list.png"))
            page.evaluate("() => document.querySelector('.tab[data-view=\"memo\"]').click()")
            page.wait_for_timeout(600)
            memo = page.evaluate(STATE_JS)
            c.ok(memo["sw"] <= memo["vw"] + 1, "월별 메모 가로 넘침 없음", "sw=%s vw=%s" % (memo["sw"], memo["vw"]))
            page.screenshot(path=str(SHOT / "ipad_768_memo.png"))
            ctx.close()

            # ---- 4. 아이패드 프로 12.9 (1024×1366 세로 / 1366×1024 가로) ----
            for w, h, tag in [(1024, 1366, "1024"), (1366, 1024, "1366")]:
                print("\n4. 아이패드 %d×%d" % (w, h))
                ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                          has_touch=True)
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.add_init_script(FIXED_DATE)
                page.goto(BASE + "index.html", wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                page.evaluate(SEED)
                page.reload(wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                page.wait_for_timeout(800)
                m = page.evaluate(STATE_JS)
                c.ok(m["sw"] <= m["vw"] + 1, "%s 가로 넘침 없음" % tag, "sw=%s vw=%s" % (m["sw"], m["vw"]))
                c.ok(m["paperW"] >= 900 - 8, "%s 종이 폭 900px 이상" % tag, str(m["paperW"]))
                # 종이 아래에 어두운 빈 판이 남지 않는다 (.wd-scroll 이 종이 높이에 맞춰 줄어든다)
                gap = page.evaluate(r"""() => {
                  const s = document.querySelector('#wdScroll');
                  const p = document.querySelector('#wdPage');
                  return Math.round(s.getBoundingClientRect().height - p.getBoundingClientRect().height);
                }""")
                c.ok(gap <= 24, "%s 종이 아래 빈 판 없음 (여백 %dpx)" % (tag, gap), str(gap))
                c.ok(not errs, "%s 스크립트 오류 없음" % tag, str(errs[:2]))
                page.screenshot(path=str(SHOT / ("ipad_%s_week.png" % tag)))
                ctx.close()

            # ---- 5. PWA 준비물 ----
            print("\n5. PWA 준비물")
            ctx = browser.new_context(viewport={"width": 768, "height": 1024})
            page = ctx.new_page()
            page.goto(BASE + "index.html", wait_until="load")
            pwa = page.evaluate(r"""async () => {
              const m = document.querySelector('link[rel="manifest"]');
              const out = {manifestHref: m ? m.getAttribute('href') : '',
                appleCapable: (document.querySelector('meta[name="apple-mobile-web-app-capable"]') || {}).content || '',
                appleTitle: (document.querySelector('meta[name="apple-mobile-web-app-title"]') || {}).content || '',
                touchIcon: (document.querySelector('link[rel="apple-touch-icon"]') || {}).href || '',
                theme: (document.querySelector('meta[name="theme-color"]') || {}).content || ''};
              try {
                const r = await fetch(m.getAttribute('href'));
                const j = await r.json();
                out.manifest = {name: j.name, short: j.short_name, start: j.start_url, display: j.display,
                  icons: (j.icons || []).map(i => i.sizes + ' ' + i.src)};
                out.manifestStatus = r.status;
              } catch (e) { out.manifestError = String(e); }
              return out;
            }""")
            c.ok(pwa["manifestHref"].endswith("manifest.webmanifest"), "manifest 링크", pwa["manifestHref"])
            c.ok(pwa.get("manifestStatus") == 200, "manifest 를 받는다", str(pwa.get("manifestStatus")))
            mf = pwa.get("manifest") or {}
            c.ok(mf.get("name") == "누룽지 위클리 다이어리", "앱 이름", str(mf.get("name")))
            c.ok(mf.get("short") == "누룽지 다이어리", "홈 화면 이름", str(mf.get("short")))
            c.ok(mf.get("display") == "standalone", "전체화면(standalone)", str(mf.get("display")))
            c.ok(len(mf.get("icons") or []) >= 3, "아이콘 3종 이상", str(mf.get("icons")))
            c.ok(pwa["appleCapable"] == "yes", "apple-mobile-web-app-capable", pwa["appleCapable"])
            c.ok(pwa["appleTitle"] == "누룽지 다이어리", "apple-mobile-web-app-title", pwa["appleTitle"])
            c.ok("icon-180.png" in (pwa["touchIcon"] or ""), "apple-touch-icon 180", pwa["touchIcon"])
            # 아이콘 파일이 실제로 있는가
            icons = page.evaluate(r"""async () => {
              const out = {};
              for (const u of ['icons/icon-180.png', 'icons/icon-192.png', 'icons/icon-512.png',
                               'icons/icon-512-maskable.png', 'sw.js']) {
                try { const r = await fetch(u); out[u] = r.status; } catch (e) { out[u] = String(e); }
              }
              return out;
            }""")
            c.ok(all(v == 200 for v in icons.values()), "아이콘·sw.js 파일이 있다", str(icons))
            has_sw = page.evaluate("async () => { const r = await fetch('sw.js'); const t = await r.text(); return /addEventListener\\('fetch'/.test(t) && /nurungji-diary-/.test(t); }")
            c.ok(has_sw, "sw.js 에 fetch 처리·캐시 이름이 있다")
            ctx.close()

            # ---- 6. PC·폰 판이 그대로인가 ----
            print("\n6. PC·폰 판 구분")
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            page.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            plat = page.evaluate("() => NurungjiSync.platform")
            c.ok(plat == "pc", "127.0.0.1 은 PC 판으로 남는다", plat)
            c.ok(page.evaluate("() => !document.body.classList.contains('web-mode')"),
                 "PC 판에는 web-mode 가 붙지 않는다")
            ctx.close()

            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            page.add_init_script("window.NurungjiBridge = { appVersion: () => '1.5.2', "
                                 "googleConnected: () => false, googleConnect: () => {}, "
                                 "googleDisconnect: () => {} };")
            av_err = []
            page.on("pageerror", lambda e: av_err.append(str(e)))
            page.goto(BASE + "index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            plat = page.evaluate("() => NurungjiSync.platform")
            c.ok(plat == "android", "브리지가 있으면 폰 판으로 남는다", plat)
            card = page.evaluate("""() => { document.querySelector('#settingsBtn').click();
              return new Promise(r => setTimeout(() => r({
                secret: !!document.querySelector('#syncClientSecret'),
                webHint: !!document.querySelector('#syncWebHint')}), 400)); }""")
            c.ok(card["secret"] and not card["webHint"], "폰 판 동기화 카드는 그대로 (보안 비밀 칸, 웹 안내 없음)",
                 str(card))
            c.ok(not av_err, "폰 판 스크립트 오류 없음", str(av_err[:2]))
            ctx.close()

            # ---- 7. 폰 기준 고정 종이 — 기기별 같은 줄바꿈·사진·계좌 좌표 (v1.5.1) ----
            print("\n7. 폰 기준 고정 종이 — 360 · 768 · 1024 · 1366 · 1920")

            def load(w, h):
                c2 = browser.new_context(viewport={"width": w, "height": h},
                                         device_scale_factor=2 if w < 900 else 1)
                pg = c2.new_page()
                pg.add_init_script(FIXED_DATE)
                pg.goto(BASE + "index.html", wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                pg.evaluate(SEED)
                pg.evaluate(EXTRA_SEED)
                pg.reload(wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                pg.wait_for_timeout(900)
                return c2, pg

            geoms = {}
            for w, h, tag in [(360, 780, "폰360"), (768, 1024, "아이패드768"), (1024, 1366, "아이패드1024"),
                              (1366, 1024, "아이패드1366"), (1920, 1080, "PC1920")]:
                c2, pg = load(w, h)
                g = pg.evaluate(GEOM_JS)
                pg.evaluate("() => document.querySelector('#wzPhoto').click()")
                pg.wait_for_timeout(550)
                gm = pg.evaluate(GEOM_JS)
                pg.evaluate("() => document.querySelector('#wzPhoto').click()")
                pg.wait_for_timeout(300)
                geoms[tag] = (g, gm)
                pg.screenshot(path=str(SHOT / ("v151_fixed_%s.png" % tag)))
                c2.close()
            ref = geoms["폰360"][0]
            c.ok(ref["displayW"] >= 892, "폰 360 에서 종이 900px", str(ref["displayW"]))
            for tag, (g, gm) in geoms.items():
                c.ok(abs(g["layoutW"] - ref["layoutW"]) <= 1 and abs(g["layoutH"] - ref["layoutH"]) <= 1,
                     "%s 종이 배치 폭이 폰과 같다 (재흐름 없음)" % tag,
                     "layout %s×%s vs 폰 %s×%s" % (g["layoutW"], g["layoutH"], ref["layoutW"], ref["layoutH"]))
                c.ok(abs(g["displayW"] - g["layoutW"] * g["scale"]) <= 2,
                     "%s 표시는 transform 확대일 뿐" % tag,
                     "display %s · layout %s × %.3f" % (g["displayW"], g["layoutW"], g["scale"]))
                bad = []
                for ds, rc in ref["cells"].items():
                    gc = g["cells"].get(ds)
                    if not gc:
                        bad.append("%s 없음" % ds)
                        continue
                    if gc["lines"] != rc["lines"]:
                        bad.append("%s 줄 %s≠%s" % (ds, gc["lines"], rc["lines"]))
                    for key in ("cell", "inner", "ph", "acc"):
                        a, b = gc.get(key), rc.get(key)
                        if (a is None) != (b is None):
                            bad.append("%s %s 유무" % (ds, key))
                            continue
                        if a is None:
                            continue
                        for k in ("x", "y", "w", "h"):
                            if abs(a[k] - b[k]) > 0.006:
                                bad.append("%s %s.%s %+.3f" % (ds, key, k, a[k] - b[k]))
                    if gc["fs"] and rc["fs"] and len(gc["fs"]) == len(rc["fs"]):
                        if any(abs(x - y) > 0.06 for x, y in zip(gc["fs"], rc["fs"])):
                            bad.append("%s 계좌 글자 %s vs %s" % (ds, gc["fs"], rc["fs"]))
                c.ok(not bad, "%s 줄바꿈·사진·계좌 좌표가 폰과 같다" % tag, "; ".join(bad[:4]))
                moved = []
                for ds, rc in g["cells"].items():
                    a = rc.get("ph")
                    b = gm["cells"].get(ds, {}).get("ph")
                    if a is None or b is None:
                        continue
                    for k in ("x", "y", "w", "h"):
                        if abs(a[k] - b[k]) > 0.004:
                            moved.append("%s %s %+.3f" % (ds, k, b[k] - a[k]))
                c.ok(not moved, "%s 사진 배치 중에도 사진 영역이 같은 자리" % tag, "; ".join(moved[:4]))

            # ---- 8. PDF(인쇄 장)도 화면과 같은 자리 ----
            print("\n8. PDF 인쇄 장 — 화면과 같은 자리")
            for tag in ("폰360", "아이패드1366"):
                w, h = {"폰360": (360, 780), "아이패드1366": (1366, 1024)}[tag]
                c2, pg = load(w, h)
                g = pg.evaluate(GEOM_JS)
                pg.evaluate("async () => { await window.NurungjiTest.buildWeekPrintHere(); }")
                pg.wait_for_timeout(500)
                pg.evaluate("() => document.body.classList.add('year-preview')")
                pg.wait_for_timeout(700)
                pdfg = pg.evaluate(PDF_GEOM_JS)
                c.ok(pdfg is not None, "%s 인쇄 장을 그렸다" % tag, str(pdfg))
                if pdfg:
                    c.ok(abs(pdfg["pageW"] - 1069.6) <= 2, "%s 인쇄 장 폭이 화면 종이와 같다" % tag,
                         str(pdfg["pageW"]))
                    bad = []
                    for ds, rc in g["cells"].items():
                        pc = pdfg["cells"].get(ds)
                        if not pc:
                            bad.append("%s 없음" % ds)
                            continue
                        for key in ("ph", "acc"):
                            a, b = rc.get(key), pc.get(key)
                            if (a is None) != (b is None):
                                bad.append("%s %s 유무" % (ds, key))
                                continue
                            if a is None:
                                continue
                            ay = (a["y"] - rc["cell"]["y"]) / rc["cell"]["h"]
                            ah = a["h"] / rc["cell"]["h"]
                            if abs(ay - b["y"]) > 0.008 or abs(ah - b["h"]) > 0.008:
                                bad.append("%s %s y %.3f≠%.3f" % (ds, key, ay, b["y"]))
                    c.ok(not bad, "%s PDF 사진·계좌 자리가 화면과 같다" % tag, "; ".join(bad[:4]))
                pg.evaluate("() => { window.NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")
                pg.wait_for_timeout(300)
                c2.close()
            browser.close()
    finally:
        httpd.shutdown()
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
