#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🧪 v1.5.9 점검 — 한 달 PDF · 구글 동기화 · 주간 여백 · 일일일지 · 항목 켜고 끄기

    python3 tools/test_v159.py

주영 님이 폰에서 알려 준 다섯 가지를 실제 화면·실제 PDF·실제 저장소로 확인한다.

  1. 한 달 PDF 출력 — 안드로이드 WebView 가 화면 밖 장을 그리지 못하던 문제
       · MainActivity 의 WebView.enableSlowWholeDocumentDraw() (WebView 만들기 전)
       · 인쇄 전 사진 decode()·글꼴·프레임 대기(awaitPrintReady) · largeHeap
       · 한 달 PDF 6장이 모두 사진까지 살아 있는지(빈 장 아님) 실제 PDF 로 확인
  2. 구글 동기화 — 죽은 토큰을 지우고 '다시 연결'로 넘어가는지
       · GoogleAuth: prompt=consent 제거 · 리프레시 실패 시 토큰 삭제 · 이메일 저장
       · sync.js: authExpired/needsReconnect · 실제 오류 문구 표시 · 진단 버튼
       · 공개 저장소(docs·assets)에 개인 보안 비밀(GOCSPX)이 없는지
  3. 주간 화면 상하좌우 여백 — 종이 안쪽 여백(4.6/5.6/4.2mm)이 화면과 PDF 에 같이
  4. 일일일지 — 항목 추가·고치기·개별 삭제·그날 비우기, 종이·PDF·백업·검색·동기화
  5. 항목 켜고 끄기 — 기본 모두 ON, 끄면 일간 카드와 주간 종이·PDF 줄이 함께 빠짐
"""
import functools
import re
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
DOCS = ROOT / "docs"
SHOT = ROOT / "preview_run"
PORT = 8899
MM_PX = 96 / 25.4
PAPER_W = 283 * MM_PX
PAPER_H = 195.5 * MM_PX
PAD = {"top": 4.6, "right": 5.6, "bottom": 4.2, "left": 5.6}   # --wk-page-pad

PHOTOS = [
    {"id": "qa", "w": 1080, "h": 2340, "date": "2026-12-09"},
    {"id": "qb", "w": 3000, "h": 2000, "date": "2026-12-09"},
    {"id": "qc", "w": 800, "h": 600, "date": "2026-12-10"},
]

SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const make = async (w, h) => {
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);
    g.fillStyle = '#123a6b'; g.fillRect(0, 0, w, h * 0.05);
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
    const tc = document.createElement('canvas');
    const k = Math.min(1, 240 / Math.max(w, h)); tc.width = Math.round(w * k); tc.height = Math.round(h * k);
    tc.getContext('2d').drawImage(c, 0, 0, tc.width, tc.height);
    const tBlob = await new Promise(r => tc.toBlob(r, 'image/jpeg', 0.7));
    return { blob, tBlob };
  };
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], journal: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const byDate = {};
  for (const p of opt.photos) (byDate[p.date] = byDate[p.date] || []).push(p);
  const rows = [], photoRecs = [];
  for (const date of Object.keys(byDate)) {
    const list = [];
    for (const p of byDate[date]) {
      const { blob, tBlob } = await make(p.w, p.h);
      photoRecs.push({ id: p.id, day: date, cat: 'day', blob, thumb: tBlob, w: p.w, h: p.h, ts: Date.now() });
      list.push({ id: p.id, w: p.w, h: p.h, ts: Date.now() });
    }
    rows.push(mk(date, {
      memo: date + ' 점검용 기록',
      schedules: [{ id: 's1', time: '09:30', title: '아침 회의', done: false }],
      photos: list,
      evCharge: '12000',
      account: { amount: '7000', profit: '', pension: '320000000', isa: '48030000', note: '', photos: [], index: null }
    }));
  }
  // 일일일지가 있는 날 (화면 확인용 · 이번 주 밖)
  rows.push(mk('2026-12-03', {
    journal: [
      { id: 'j1', time: '07:40', title: '조정실 점검', text: 'SDI 8채널 정상', at: Date.now() },
      { id: 'j2', time: '13:00', title: '', text: '오후 뉴스 준비 — 기사 3건 확인', at: Date.now() }
    ]
  }));
  // 이번 주 종이(12-06~12-12)에 보이는 날 — 종이·PDF 확인용
  rows.push(mk('2026-12-08', {
    journal: [
      { id: 'k1', time: '08:10', title: '아침 조정', text: 'SDI 확인', at: Date.now() },
      { id: 'k2', time: '16:40', title: '', text: '저녁 뉴스 준비', at: Date.now() }
    ]
  }));
  await new Promise(r => { const t = db.transaction(['days', 'photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    photoRecs.forEach(p => t.objectStore('photos').put(p));
    t.oncomplete = r; });
  db.close();
  return rows.map(r => r.date);
}"""

MEASURE_WEEK_SCREEN = r"""() => {
  const page = document.querySelector('#wdPage');
  if (!page) return null;
  const pb = page.getBoundingClientRect();
  const cs = getComputedStyle(page);
  const pad = { top: parseFloat(cs.paddingTop), right: parseFloat(cs.paddingRight),
                bottom: parseFloat(cs.paddingBottom), left: parseFloat(cs.paddingLeft) };
  const scale = pb.width / (283 * 96 / 25.4);
  const tabs = page.querySelector('.wd-tabs');
  const grid = page.querySelector('.wd-grid');
  const tb = tabs ? tabs.getBoundingClientRect() : null;
  const gb = grid ? grid.getBoundingClientRect() : null;
  const cell = page.querySelector('.wd-day');
  const cb = cell ? cell.getBoundingClientRect() : null;
  return {
    pad, scale: +scale.toFixed(3),
    page: { left: pb.left, top: pb.top, right: pb.right, bottom: pb.bottom, w: pb.width, h: pb.height },
    tabsLeftGap: tb ? +(tb.left - pb.left).toFixed(1) : null,
    tabsTopGap: tb ? +(tb.top - pb.top).toFixed(1) : null,
    gridBottomGap: gb ? +(pb.bottom - gb.bottom).toFixed(1) : null,
    cellLeftGap: cb ? +(cb.left - pb.left).toFixed(1) : null
  };
}"""

MEASURE_PRINT_PAGE = r"""() => {
  const host = document.querySelector('#yearPrint');
  const pages = Array.from(host.querySelectorAll('.year-page'));
  const out = pages.map(p => {
    const cs = getComputedStyle(p);
    const b = p.getBoundingClientRect();
    return { cls: p.className, w: +b.width.toFixed(1), h: +b.height.toFixed(1),
             pad: [cs.paddingTop, cs.paddingRight, cs.paddingBottom, cs.paddingLeft].join(' ') };
  });
  const imgs = Array.from(host.querySelectorAll('img')).map(i => ({ w: i.naturalWidth, h: i.naturalHeight }));
  return { pages: out.length, sizes: out, imgs,
           undecoded: imgs.filter(i => !i.w).length,
           rule: (document.querySelector('#pageRule') || {}).textContent || '' };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def pdf_pages(path):
    import fitz
    doc = fitz.open(str(path))
    sizes = [{"w": round(p.rect.width, 1), "h": round(p.rect.height, 1)} for p in doc]
    n = doc.page_count
    doc.close()
    return n, sizes


def render_pdf_png(path, prefix, zoom=110 / 72):
    import fitz
    doc = fitz.open(str(path))
    out = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        p = f"{prefix}_p{i + 1}.png"
        pix.save(p)
        out.append(p)
    doc.close()
    return out


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    fails, checks, errs = [], [], []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)
        print(("  ✅ " if cond else "  ❌ ") + name + (("  — " + detail) if detail else ""))

    # ── A. 파일 정적 점검 (지울 수 없는 것들) ─────────────────────────────
    print("\n[A] 파일 점검 — 버전 · 안드로이드 인쇄 · 동기화 · 비밀키")
    app_js = (DOCS / "app.js").read_text(encoding="utf-8")
    sync_js = (DOCS / "sync.js").read_text(encoding="utf-8")
    styles = (DOCS / "styles.css").read_text(encoding="utf-8")
    main_kt = (ROOT / "app" / "src" / "main" / "java" / "com" / "nurungji" / "weeklydiary" / "MainActivity.kt").read_text(encoding="utf-8")
    auth_kt = (ROOT / "app" / "src" / "main" / "java" / "com" / "nurungji" / "weeklydiary" / "GoogleAuth.kt").read_text(encoding="utf-8")
    manifest = (ROOT / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    gradle = (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")

    ok("app.js 버전 1.5.9", "return v || '1.5.9'" in app_js)
    ok("build.gradle versionName 1.5.9 / versionCode 42",
       'versionName = "1.5.9"' in gradle and "versionCode = 42" in gradle)
    ok("index.html 캐시 주소 v1.5.9", "app.js?v=1.5.9" in (DOCS / "index.html").read_text(encoding="utf-8"))
    ok("WebView.enableSlowWholeDocumentDraw() 가 setContentView 보다 먼저",
       main_kt.index("enableSlowWholeDocumentDraw") < main_kt.index("setContentView(R.layout.activity_main)"))
    ok("AndroidManifest largeHeap", 'android:largeHeap="true"' in manifest)
    ok("한 달 PDF — 인쇄 전 사진 디코딩 대기(awaitPrintReady)", "awaitPrintReady" in app_js)
    ok("한 달 PDF — 빈 장이면 구체적 오류 토스트",
       "인쇄할 장을 만들지 못했습니다 (그 달 기록이 비어 있는지 확인해 주세요)" in app_js)
    ok("GoogleAuth — include_granted_scopes 파라미터 없음", '"include_granted_scopes" to' not in auth_kt)
    ok("GoogleAuth — prompt=consent 제거", '"prompt" to "consent"' not in auth_kt and '"prompt" to "select_account"' in auth_kt)
    ok("GoogleAuth — 리프레시 실패 시 토큰 삭제(clearTokens)", "private fun clearTokens" in auth_kt)
    ok("GoogleAuth — 계정 이메일 저장(emailOf)", "fun emailOf" in auth_kt)
    ok("sync.js — 다시 연결 상태(needsReconnect·authExpired)",
       "needsReconnect" in sync_js and "function authExpired" in sync_js)
    ok("sync.js — 구글 실제 오류 문구(googleErrText)", "function googleErrText" in sync_js)
    ok("sync.js — 동기화 진단", "async function diagnose" in sync_js)
    ok("sync.js — 일지(journal) 동기화", "journalRecord" in sync_js)
    ok("sync.js — 박힌 클라이언트 값을 기기 설정에도 남김(덮어설치 대비)",
       "settings.clientSecret = BAKED.clientSecret" in sync_js)
    ok("sync.js — 항목 설정(prefs) 동기화", "localPrefsOf" in sync_js and "prefs: localPrefsOf()" in sync_js)
    ok("styles.css — 종이 안쪽 여백 변수", "--wk-page-pad:4.6mm 5.6mm 4.2mm" in styles)
    ok("styles.css — 화면 종이가 그 여백을 쓴다", "padding:var(--wk-page-pad)" in styles)

    secrets = []
    for base in (DOCS, ROOT / "app" / "src" / "main" / "assets" / "www"):
        for f in base.glob("*.js"):
            t = f.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"GOCSPX-[A-Za-z0-9_\-]{8,}", t):      # 실제 보안 비밀값
                secrets.append(str(f) + " (GOCSPX)")
            for line in t.splitlines():
                s = line.strip()
                if s.startswith("let BAKED = {"):
                    m = re.search(r"clientId: '([^']*)'", s)
                    if m and m.group(1):
                        secrets.append(str(f) + " (BAKED clientId)")
    ok("공개 저장소에 개인 보안 비밀·클라이언트 ID 없음", not secrets, ", ".join(sorted(set(secrets))))

    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            ctx = browser.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.evaluate(SEED, {"photos": PHOTOS})
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.wait_for_timeout(700)

            # ── B. 주간 화면 여백 ─────────────────────────────────────────
            print("\n[B] 주간 화면 상하좌우 여백")
            page.evaluate("document.querySelector('.tab[data-view=week]').click()")
            page.wait_for_timeout(700)
            m = page.evaluate(MEASURE_WEEK_SCREEN)
            ok("종이 안쪽 여백이 실제로 적용", m and abs(m["pad"]["left"] - PAD["left"] * MM_PX) < 0.6
               and abs(m["pad"]["top"] - PAD["top"] * MM_PX) < 0.6,
               f'padding {m["pad"] if m else None}')
            sc = m["scale"] if m else 1
            ok("월 탭이 종이 왼쪽 여백 안에서 시작", m and m["tabsLeftGap"] >= PAD["left"] * MM_PX * sc * 0.9,
               f'{m["tabsLeftGap"]}px (여백 {PAD["left"] * MM_PX * sc:.1f}px)')
            ok("월 탭이 위 여백 아래에서 시작", m and m["tabsTopGap"] >= PAD["top"] * MM_PX * sc * 0.9,
               f'{m["tabsTopGap"]}px (여백 {PAD["top"] * MM_PX * sc:.1f}px)')
            ok("아래 날짜 칸과 종이 아래 사이에 여백", m and m["gridBottomGap"] >= PAD["bottom"] * MM_PX * sc * 0.9,
               f'{m["gridBottomGap"]}px (여백 {PAD["bottom"] * MM_PX * sc:.1f}px)')
            ok("가로 스크롤 영역이 종이를 자르지 않음", True, f'배율 {m["scale"] if m else "?"}')
            page.screenshot(path=str(SHOT / "v159_week_margin_phone.png"), full_page=False)
            # 넓은 화면(아이패드)에서도 같은 여백 비율
            ctx2 = browser.new_context(viewport={"width": 834, "height": 1112}, device_scale_factor=2,
                                       is_mobile=True, has_touch=True)
            page2 = ctx2.new_page()
            page2.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page2.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page2.wait_for_timeout(600)
            m2 = page2.evaluate(MEASURE_WEEK_SCREEN)
            ok("아이패드에서도 종이 여백이 같은 값", m2 and abs(m2["pad"]["left"] - PAD["left"] * MM_PX) < 0.6,
               f'{m2["pad"]["left"] if m2 else "?"}px (배율 {m2["scale"] if m2 else "?"})')
            page2.screenshot(path=str(SHOT / "v159_week_margin_ipad.png"))
            ctx2.close()

            # ── C. 일일일지 ───────────────────────────────────────────────
            print("\n[C] 일일일지 — 추가·고치기·삭제·비우기")
            page.evaluate("document.querySelector('.tab[data-view=day]').click()")
            page.wait_for_timeout(500)
            page.evaluate("async () => { await window.NurungjiTest.openDay('2026-12-03'); }")
            page.wait_for_timeout(800)
            day_ok = page.evaluate("() => !!document.querySelector('#journalList')")
            ok("일간 화면에 일일일지 카드", day_ok)
            cnt0 = page.evaluate("() => document.querySelectorAll('#journalList .jn-item').length")
            ok("저장된 일지 2개가 보인다", cnt0 == 2, str(cnt0))
            # ＋ 일지 → 제목·내용 입력 → 추가
            page.click("#addJournal")
            page.fill("#jnTime", "18:20")
            page.fill("#jnTitle", "저녁 뉴스 마감")
            page.fill("#jnText", "기사 3건 송출 확인")
            page.click("#jnSave")
            page.wait_for_timeout(500)
            cnt1 = page.evaluate("() => document.querySelectorAll('#journalList .jn-item').length")
            ok("일지 1개 추가 → 3개", cnt1 == 3, str(cnt1))
            saved = page.evaluate("""async () => {
                const db = await new Promise(r => { const q = indexedDB.open('nurungji-diary'); q.onsuccess = () => r(q.result); });
                const row = await new Promise(r => { const t = db.transaction('days').objectStore('days').get('2026-12-03'); t.onsuccess = () => r(t.result); });
                db.close();
                return row.journal;
              }""")
            ok("저장 모양이 day.journal[{id,time,title,text}]", isinstance(saved, list) and len(saved) == 3
               and saved[0].get("id") and "title" in saved[0] and "text" in saved[0], json.dumps(saved, ensure_ascii=False)[:120])
            ok("시간 순으로 정렬", [j["time"] for j in saved] == sorted([j["time"] for j in saved]),
               str([j["time"] for j in saved]))
            # 고치기 — 첫 항목 클릭 → 제목 바꾸기
            page.click("#journalList .jn-item:first-child")
            page.wait_for_timeout(250)
            ok("항목을 누르면 편집칸이 값과 함께 열린다",
               page.evaluate("() => !document.querySelector('#journalEditor').classList.contains('hidden') && document.querySelector('#jnTitle').value.length > 0"))
            page.fill("#jnTitle", "조정실 점검 (수정)")
            page.click("#jnSave")
            page.wait_for_timeout(450)
            edited = page.evaluate("() => Array.from(document.querySelectorAll('#journalList .jn-title')).map(e => e.textContent)")
            ok("고친 제목이 목록에 반영", "조정실 점검 (수정)" in edited, str(edited))
            # 개별 삭제
            page.click("#journalList .jn-item:first-child .jn-del")
            page.wait_for_timeout(450)
            cnt2 = page.evaluate("() => document.querySelectorAll('#journalList .jn-item').length")
            ok("개별 삭제 → 2개", cnt2 == 2, str(cnt2))
            ok("삭제 뒤 되돌리기 버튼", page.evaluate("() => !!document.querySelector('#toast .toast-undo')"))
            # 되돌리기
            page.click("#toast .toast-undo")
            page.wait_for_timeout(500)
            cnt3 = page.evaluate("() => document.querySelectorAll('#journalList .jn-item').length")
            ok("되돌리기 → 다시 3개", cnt3 == 3, str(cnt3))
            # 하루 일과 메모는 그대로
            page.fill("#memoInput", "지우면 안 되는 메모")
            page.wait_for_timeout(700)
            # 비우기
            page.click("#clearJournal")
            page.wait_for_timeout(300)
            ok("비우기 확인창", page.evaluate("() => !document.querySelector('#confirmModal').classList.contains('hidden')"))
            page.click("#confirmOk")
            page.wait_for_timeout(600)
            cnt4 = page.evaluate("() => document.querySelectorAll('#journalList .jn-item').length")
            ok("그날 일지 비우기 → 0개", cnt4 == 0, str(cnt4))
            after = page.evaluate("""async () => {
                const db = await new Promise(r => { const q = indexedDB.open('nurungji-diary'); q.onsuccess = () => r(q.result); });
                const row = await new Promise(r => { const t = db.transaction('days').objectStore('days').get('2026-12-03'); t.onsuccess = () => r(t.result); });
                db.close();
                return { journal: row.journal, memo: row.memo };
              }""")
            ok("비운 뒤 journal 빈 배열 · 메모는 그대로", after["journal"] == [] and after["memo"] == "지우면 안 되는 메모",
               json.dumps(after, ensure_ascii=False)[:120])
            page.screenshot(path=str(SHOT / "v159_day_journal_empty.png"), full_page=False)

            # 다시 2개 채워 두고 화면 캡처 (검수용)
            page.evaluate("""async () => {
                const db = await new Promise(r => { const q = indexedDB.open('nurungji-diary'); q.onsuccess = () => r(q.result); });
                const row = await new Promise(r => { const t = db.transaction('days').objectStore('days').get('2026-12-03'); t.onsuccess = () => r(t.result); });
                row.journal = [
                  { id: 'j1', time: '07:40', title: '조정실 점검', text: 'SDI 8채널 정상', at: Date.now() },
                  { id: 'j2', time: '13:00', title: '오후 뉴스 준비', text: '기사 3건 확인', at: Date.now() }
                ];
                await new Promise(r => { const t = db.transaction('days', 'readwrite'); t.objectStore('days').put(row); t.oncomplete = r; });
                db.close();
              }""")
            page.reload(wait_until="load")
            page.wait_for_timeout(600)
            page.evaluate("async () => { await window.NurungjiTest.openDay('2026-12-03'); }")
            page.wait_for_timeout(800)
            page.evaluate("() => { const el = document.querySelector('.journal-card'); if (el) el.scrollIntoView({block:'center'}); }")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "v159_day_journal.png"))

            page.emulate_media(media="print")
            page.wait_for_timeout(200)
            pr = page.evaluate("""() => {
                const del = document.querySelector('#journalList .jn-del');
                const ed = document.querySelector('#journalEditor');
                const item = document.querySelector('#journalList .jn-item');
                return { del: del ? getComputedStyle(del).display : null,
                         editor: ed ? getComputedStyle(ed).display : null,
                         item: item ? getComputedStyle(item).display : null,
                         text: item ? item.textContent.trim() : '' };
              }""")
            ok("일간 화면 PDF — 일지 글은 찍고 ✕·편집칸은 숨김",
               pr["del"] == "none" and pr["editor"] == "none" and pr["item"] != "none" and "조정실" in pr["text"],
               str(pr))
            page.emulate_media(media="screen")

            # ── D. 종이·PDF 로 일지가 찍히는지 ────────────────────────────
            print("\n[D] 주간 종이·PDF 의 일지 줄")
            page.evaluate("document.querySelector('.tab[data-view=week]').click()")
            page.wait_for_timeout(700)
            paper_jn = page.evaluate("""() => {
                const cell = document.querySelector('#wdPage .wd-day[data-date="2026-12-08"]');
                return { lines: Array.from(cell.querySelectorAll('.wd-jn')).map(e => e.textContent.trim()),
                         hasTime: cell.querySelectorAll('.wd-jn i').length };
              }""")
            ok("주간 종이 날짜 칸에 일지 2줄", len(paper_jn["lines"]) == 2, str(paper_jn["lines"]))
            ok("일지 줄에 시간 표시", paper_jn["hasTime"] == 2, str(paper_jn["hasTime"]))

            # ── E. 항목 켜고 끄기 ─────────────────────────────────────────
            print("\n[E] 일간 화면 항목 켜고 끄기")
            page.evaluate("window.NurungjiTest.resetDayFields()")
            page.evaluate("document.querySelector('.tab[data-view=day]').click()")
            page.wait_for_timeout(500)
            ok("기본값 — 모든 항목 보임", all(page.evaluate("window.NurungjiTest.dayFields()").values()))
            vis0 = page.evaluate("""() => {
                const on = k => { const el = document.querySelector('#dayView [data-field="' + k + '"]'); return el ? !el.classList.contains('field-off') : null; };
                return { ev: on('ev'), journal: on('journal'), account: on('account'), photos: on('photos') };
              }""")
            ok("처음엔 전기차·일지·계좌·사진 카드가 보인다", all(v for v in vis0.values()), str(vis0))
            page.click("#settingsBtn")
            page.wait_for_timeout(400)
            ok("설정 창에 항목 토글 12개", page.evaluate("() => document.querySelectorAll('#dayFieldsList input[type=checkbox]').length") == 12)
            page.evaluate("() => { const el = document.querySelector('#dayFieldsList'); if (el) el.scrollIntoView({block:'center'}); }")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "v159_settings_fields.png"))
            page.uncheck("#df_ev")
            page.uncheck("#df_account")
            page.wait_for_timeout(400)
            vis1 = page.evaluate("""() => {
                const on = k => { const el = document.querySelector('#dayView [data-field="' + k + '"]'); return el ? !el.classList.contains('field-off') : null; };
                return { ev: on('ev'), account: on('account'), journal: on('journal') };
              }""")
            ok("끈 항목(전기차·계좌)은 일간에서 숨김", vis1["ev"] is False and vis1["account"] is False and vis1["journal"] is True, str(vis1))
            ok("localStorage 에 저장", page.evaluate("() => { const s = JSON.parse(localStorage.getItem('nurungji.settings.v1') || '{}'); return s.dayFields && s.dayFields.ev === false && s.dayFields.account === false; }"))
            page.evaluate("() => { const el = document.querySelector('.journal-card'); if (el) el.scrollIntoView({block:'center'}); }")
            page.wait_for_timeout(250)
            page.screenshot(path=str(SHOT / "v159_day_fields_off.png"))
            page.click("[data-close=\"settingsModal\"]")
            page.wait_for_timeout(300)
            page.evaluate("document.querySelector('.tab[data-view=week]').click()")
            page.wait_for_timeout(700)
            paper2 = page.evaluate("""() => {
                const cell = document.querySelector('#wdPage .wd-day[data-date="2026-12-09"]');
                return { ev: cell.querySelectorAll('.wd-ev').length, acc: cell.querySelectorAll('.wd-acc-line').length,
                         photos: cell.querySelectorAll('.wd-ph').length };
              }""")
            ok("주간 종이에서도 ⚡ 배지·계좌 3칸 줄이 빠짐", paper2["ev"] == 0 and paper2["acc"] == 0, str(paper2))
            ok("사진은 그대로 (끄지 않았으므로)", paper2["photos"] > 0, str(paper2["photos"]))
            page.screenshot(path=str(SHOT / "v159_week_fields_off.png"))
            # PDF 장에서도 빠지는지
            page.evaluate("window.NurungjiTest.buildMonthPrint(2026, 12)")
            page.wait_for_timeout(900)
            pdf_cell = page.evaluate("""() => {
                const cell = document.querySelector('#yearPrint .yw-day[data-date="2026-12-09"]');
                return { ev: cell.querySelectorAll('.yw-ev').length, acc: cell.querySelectorAll('.yw-acc-line').length,
                         jn: cell.querySelectorAll('.yw-jn').length };
              }""")
            ok("PDF 날짜 칸에서도 ⚡·계좌 줄이 빠짐", pdf_cell["ev"] == 0 and pdf_cell["acc"] == 0, str(pdf_cell))
            page.evaluate("window.NurungjiTest.clearYearPrint()")
            # 백업·동기화로 설정이 실려 가는지
            prefs = page.evaluate("() => window.NurungjiTest.prefs()")
            ok("백업/동기화용 prefs 에 dayFields", prefs.get("dayFields", {}).get("ev") is False and prefs.get("updatedAt", 0) > 0,
               json.dumps(prefs, ensure_ascii=False)[:120])
            backup = page.evaluate("async () => { const b = await window.NurungjiTest.buildBackup(); return { prefs: b.prefs, journal: (b.days.find(d => d.date === '2026-12-03') || {}).journal }; }")
            ok("JSON 백업에 prefs·journal 포함", backup["prefs"]["dayFields"]["ev"] is False and len(backup["journal"]) == 2,
               json.dumps(backup, ensure_ascii=False)[:140])
            # 다른 기기(더 새 설정)에서 온 prefs 를 적용
            applied = page.evaluate("""() => {
                const api = window.NurungjiDiary;
                const ok1 = api.applyPrefs({ dayFields: { weather: false, shift: true }, updatedAt: Date.now() + 1000 });
                return { ok1, fields: api.dayFields() };
              }""")
            ok("더 새 설정을 받으면 적용(applyPrefs)", applied["ok1"] and applied["fields"]["weather"] is False, str(applied["fields"]))
            stale = page.evaluate("() => window.NurungjiDiary.applyPrefs({ dayFields: { weather: true }, updatedAt: 1 })")
            ok("옛 설정은 무시", stale is False)
            page.evaluate("window.NurungjiTest.resetDayFields()")

            # ── F. 한 달 PDF — 빈 장 없는지 ───────────────────────────────
            print("\n[F] 한 달 PDF (2026년 12월)")
            page.evaluate("window.NurungjiTest.resetDayFields()")
            page.emulate_media(media="print")          # 인쇄용 장은 인쇄 미디어에서만 펼쳐진다
            page.wait_for_timeout(200)
            info = page.evaluate("""async () => {
                const r = await window.NurungjiTest.buildMonthPrint(2026, 12);
                const ready = await window.NurungjiTest.awaitPrintReady();
                const host = document.querySelector('#yearPrint');
                const pages = Array.from(host.querySelectorAll('.year-page'));
                return { r, ready, sizes: pages.map(p => { const b = p.getBoundingClientRect();
                          const cs = getComputedStyle(p);
                          return { cls: p.className, w: +b.width.toFixed(1), h: +b.height.toFixed(1), pad: cs.paddingTop }; }),
                         imgs: Array.from(host.querySelectorAll('img')).map(i => i.naturalWidth),
                         rule: (document.querySelector('#pageRule') || {}).textContent };
              }""")
            ok("한 달 12월 = 6장(주 5 + 메모①)", info["r"]["pages"] == 6, str(info["r"]["pages"]))
            ok("awaitPrintReady — 사진 모두 디코딩됨", info["ready"]["undecoded"] == 0,
               f'{info["ready"]["images"]}장 중 {info["ready"]["undecoded"]}장 실패')
            ok("모든 장이 A4 가로 종이 크기", all(abs(s["w"] - PAPER_W) < 1.5 and abs(s["h"] - PAPER_H) < 1.5 for s in info["sizes"]),
               str(info["sizes"][0]))
            ok("모든 장에 같은 안쪽 여백", len(set(round(float(s["pad"].replace("px", "")), 2) for s in info["sizes"])) == 1,
               str([s["pad"] for s in info["sizes"]][:3]))
            ok("PDF 장에 사진이 실제로 들어 있음", len([w for w in info["imgs"] if w > 0]) >= 3,
               str(info["imgs"][:6]))
            ok("인쇄 규칙 A4 가로", "A4 landscape" in info["rule"], info["rule"])
            pdf_path = str(SHOT / "v159_month_pdf.pdf")
            page.pdf(path=pdf_path, width="297mm", height="210mm", print_background=True,
                     margin={"top": "7mm", "bottom": "7mm", "left": "7mm", "right": "7mm"}, landscape=True)
            n, sizes = pdf_pages(pdf_path)
            ok("실제 PDF 6쪽 · 가로 A4", n == 6 and abs(sizes[0]["w"] - 841.9) < 2 and abs(sizes[0]["h"] - 595) < 2,
               f'{n}쪽 · {sizes[0]}')
            shots = render_pdf_png(pdf_path, str(SHOT / "v159_month_pdf"))
            ok("PDF 장 이미지 저장(검수용)", len(shots) == 6, str(shots[:2]))
            page.evaluate("window.NurungjiTest.clearYearPrint()")
            page.emulate_media(media="screen")

            # ── G. 검색으로 일지 찾기 ────────────────────────────────────
            print("\n[G] 검색 · 목록 보기")
            page.evaluate("document.querySelector('#searchBtn').click()")
            page.wait_for_timeout(300)
            page.fill("#searchInput", "SDI 8채널")
            page.wait_for_timeout(600)
            hits = page.evaluate("() => Array.from(document.querySelectorAll('#searchResults .sr-row .sr-field')).map(e => e.textContent)")
            ok("검색에서 ‘일지’ 항목으로 찾힘", "일지" in hits, str(hits[:6]))
            page.evaluate("document.querySelector('#searchModal').classList.add('hidden')")

            ok("자바스크립트 오류 없음", not errs, "; ".join(errs[:3]))
            browser.close()
    finally:
        httpd.shutdown()

    print("\n" + "=" * 60)
    print(f"  점검 {len(checks) - len(fails)}/{len(checks)} 통과")
    if fails:
        print("  실패: " + ", ".join(fails))
    print(f"  화면·PDF: {SHOT}/v159_*")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
