#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.4.1 점검 — 목록 보기(날짜 위·본문 전체 폭·일~토) · 주간 종이 폭 · 사진이 글자를 안 가림 · MEMO 칸

    python3 tools/test_week_v141.py

사용자가 v1.4.0 화면(2026-12-05)에서 제보한 세 가지를 같은 조건으로 확인한다.
  A. 목록 보기 — 날짜(11.30 (월))가 카드 맨 위 한 줄, 본문은 카드 전체 폭,
     다이어리 보기와 같은 일~토 주(11.29 – 12.5) — 두 화면의 날짜 범위가 같다
  B. 주간 다이어리 — ○월 메모 장을 다녀와도 종이 폭 900px(100%)이 그대로.
     v1.5.2 부터 날짜 칸은 스케치북이다 — 사진 전용 영역(.wd-pharea)은 없어지고
     사진은 칸 안 어디든(글 위·계좌 카드 위) 놓이며 서로 겹치지 않게 기본 배치된다
  C. 주간 MEMO 칸 — 칸을 누르면 그 자리에서 쓰고, 월 메모 장이 대신 열리지 않는다.
     'memo' 색인은 상단 월별 메모 화면으로 (상단 탭은 주간이 아니라 월별 메모가 선택된다)
"""
import functools
import http.server
import json
import os
import pathlib
import re
import socketserver
import sys
import threading
import time

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run"
PORT = 8953
sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402

WEEK_SUN = "2026-11-29"

# 12.01·12.05 칸에 사진을 글자 위쪽 자리(y=12%)에 놓아 둔다 —
# v1.4.0 에서는 이 사진이 일정·일기 글자를 덮었다.
EXTRA_SEED = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const c = document.createElement('canvas'); c.width = 800; c.height = 1000;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, 800, 1000);
  g.fillStyle = '#333'; g.font = '34px sans-serif';
  for (let i = 0; i < 10; i++) g.fillText('사진 속 글자 ' + (i + 1), 30, 90 + i * 80);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
  const thumb = await new Promise(res => {
    const url = URL.createObjectURL(blob); const img = new Image();
    img.onload = () => { const cc = document.createElement('canvas');
      cc.width = 192; cc.height = 240; cc.getContext('2d').drawImage(img, 0, 0, 192, 240);
      URL.revokeObjectURL(url); cc.toBlob(b => res(b), 'image/jpeg', 0.7); };
    img.src = url; });
  const rows = [['p-v141-a', '2026-12-01'], ['p-v141-b', '2026-12-05']];
  const t = db.transaction(['days', 'photos'], 'readwrite');
  const days = t.objectStore('days'), photos = t.objectStore('photos');
  rows.forEach(([id, date], n) => {
    photos.put({ id, day: date, cat: 'day', blob, thumb, w: 800, h: 1000, ts: Date.now() });
    const q = days.get(date);
    q.onsuccess = () => {
      const d = q.result; if (!d) return;
      d.photos = (d.photos || []).concat([{ id, w: 800, h: 1000, ts: Date.now(),
        layout: { x: 6 + n * 10, y: 12, w: 42, h: 52, u: 'w' } }]);
      days.put(d);
    };
  });
  await new Promise(r => { t.oncomplete = r; });
  // 사용자 화면(17892)과 같은 긴 일기 — ‘마무리’가 단어 중간에서 끊기는지 본다
  const t2 = db.transaction('days', 'readwrite');
  const q2 = t2.objectStore('days').get('2026-11-29');
  q2.onsuccess = () => {
    const d = q2.result; if (!d) return;
    d.memo = 'AI활용경진대회 결과보고서 제출완료\n본선진출자에게 AI 구독비 지원방법 공유 (총10명) 어디까지 가는가까지\n' +
      '; 진짜 뒷말들이 많음(월 보여줄지 모르겠다)\n저녁겸 여행 마무리로 횟집에서 소주한잔하며 마무리\n' +
      ';살다보면 이해못할일도 이해가 가는 시기가 온다';
    t2.objectStore('days').put(d);
  };
  await new Promise(r => { t2.oncomplete = r; });
  db.close(); return true;
}"""

LIST_MEASURE = r"""() => {
  const host = document.querySelector('#weekView');
  const cards = Array.from(document.querySelectorAll('#weekView .day-card'));
  const rect = el => { const r = el.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; };
  const out = { range: (document.querySelector('#viewRange')||{}).textContent,
                title: (document.querySelector('#viewTitle')||{}).textContent,
                cards: [], splitWord: null, styles: null };
  cards.forEach(card => {
    const head = card.querySelector('.dc-head');
    const main = card.querySelector('.dc-main');
    const date = card.querySelector('.dc-date');
    const cr = rect(card);
    const bad = card.querySelector('.dc-date, .dc-wd, .dc-md');
    out.cards.push({
      date: card.dataset.date,
      headFirst: !!head && card.firstElementChild === head,
      headW: head ? Math.round(rect(head).w) : 0,
      mainW: main ? Math.round(rect(main).w) : 0,
      cardW: Math.round(cr.w),
      mainLeft: main ? Math.round(rect(main).x) : 0,
      cardLeft: Math.round(cr.x),
      dateText: date ? date.textContent.replace(/\s+/g, ' ').trim() : '',
      bigNumLeftCol: !!card.querySelector('.dc-num')
    });
  });
  const memo = document.querySelector('#weekView .dc-memo');
  if (memo) {
    const cs = getComputedStyle(memo);
    out.styles = { wordBreak: cs.wordBreak, overflowWrap: cs.overflowWrap };
    // '마무리'가 한 줄 안에서 끊기지 않고 그려지는지 — 글자 범위의 사각형이 하나여야 한다
    const walker = document.createTreeWalker(memo, NodeFilter.SHOW_TEXT);
    let node = null, hit = -1;
    while ((node = walker.nextNode())) { const i = node.nodeValue.indexOf('마무리'); if (i >= 0) { hit = i; break; } }
    if (node && hit >= 0) {
      const r = document.createRange(); r.setStart(node, hit); r.setEnd(node, hit + 3);
      out.splitWord = { word: '마무리', rects: r.getClientRects().length };
    }
  }
  return out;
}"""

WEEK_MEASURE = r"""() => {
  const page = document.querySelector('#wdPage');
  const scroll = document.querySelector('#wdScroll');
  const rects = el => Array.from(el.getClientRects());
  const hit = (a, b) => a.left < b.right - 0.6 && b.left < a.right - 0.6 && a.top < b.bottom - 0.6 && b.top < a.bottom - 0.6;
  const out = { paperW: 0, paperH: 0, label: '', scrollW: 0, clientW: 0, page: '', cells: [], photoCells: [] };
  if (!page) return out;
  const pr = page.getBoundingClientRect();
  out.paperW = Math.round(pr.width * 10) / 10; out.paperH = Math.round(pr.height * 10) / 10;
  out.label = (document.querySelector('#wzLabel') || {}).textContent || '';
  out.scrollW = scroll ? scroll.scrollWidth : 0; out.clientW = scroll ? scroll.clientWidth : 0;
  out.page = page.dataset.page || '';
  out.range = (document.querySelector('#viewRange') || {}).textContent || '';
  document.querySelectorAll('#wdPage .wd-day').forEach(cell => {
    const inner = cell.querySelector('.wd-dinner');
    const area = cell.querySelector('.wd-pharea');
    const layer = cell.querySelector('.wd-phlayer');
    const acc = cell.querySelector('.accq');
    const cr = cell.getBoundingClientRect();
    let outCell = 0;
    const ir = inner ? inner.getBoundingClientRect() : null;
    const ar = area ? area.getBoundingClientRect() : null;
    const lr = layer ? layer.getBoundingClientRect() : null;
    let overlapText = 0, outsideArea = 0, outsideDinner = 0;
    const textRects = [];
    cell.querySelectorAll('.wd-line, .wd-memo, .wd-meal, .wd-note, .wd-phone').forEach(el => {
      textRects.push(...rects(el));
    });
    cell.querySelectorAll('.wd-ph').forEach(ph => {
      const r = ph.getBoundingClientRect();
      textRects.forEach(t => { if (hit(r, t)) overlapText++; });
      if (ar) { if (r.top < ar.top - 0.6 || r.bottom > area.getBoundingClientRect().bottom + 0.6) outsideArea++; }
      if (ir && r.top < ir.bottom - 0.6) outsideDinner++;
      if (r.left < cr.left - 0.6 || r.right > cr.right + 0.6 || r.top < cr.top - 0.6 || r.bottom > cr.bottom + 0.6) outCell++;
    });
    out.cells.push({ date: cell.dataset.date, cellW: Math.round(cr.width * 10) / 10,
      dinnerBottom: ir ? Math.round(ir.bottom * 10) / 10 : null,
      areaTop: ar ? Math.round(ar.top * 10) / 10 : null,
      areaH: ar ? Math.round(ar.height * 10) / 10 : 0,
      layerH: lr ? Math.round(lr.height * 10) / 10 : 0,
      areaOverText: !!(ir && ar && ar.top < ir.bottom - 0.6),
      overlapText: overlapText, outsideArea: outsideArea, outCell: outCell });
    if (cell.querySelector('.wd-ph')) {
      const acc2 = acc ? acc.getBoundingClientRect() : null;
      out.photoCells.push({ date: cell.dataset.date,
        textBottom: ir ? Math.round(ir.bottom * 10) / 10 : null,
        photoTop: Math.min(...Array.from(cell.querySelectorAll('.wd-ph')).map(p => p.getBoundingClientRect().top)),
        cellTop: Math.round(cr.top * 10) / 10, cellBottom: Math.round(cr.bottom * 10) / 10,
        accTop: acc2 ? Math.round(acc2.top * 10) / 10 : null,
        clip: acc2 ? Array.from(cell.querySelectorAll('.accq-v')).map(v => v.scrollWidth - v.clientWidth) : [] });
    }
  });
  return out;
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class Checker:
    def __init__(self):
        self.pass_n = 0
        self.fail = []

    def ok(self, cond, name, detail=""):
        if cond:
            self.pass_n += 1
            print(f"  ✓ {name}")
        else:
            self.fail.append(name + (" — " + detail if detail else ""))
            print(f"  ✗ {name}" + (f" — {detail}" if detail else ""))
        return cond

    def summary(self):
        total = self.pass_n + len(self.fail)
        print(f"\n결과: {self.pass_n}/{total} 통과")
        for f in self.fail:
            print("  실패:", f)
        return len(self.fail) == 0


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    c = Checker()
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.add_init_script(FIXED_DATE)   # 오늘 날짜와 상관없이 같은 주로 고정
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.evaluate(FIXED_DATE)
            page.evaluate(SEED)
            page.evaluate(EXTRA_SEED)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)

            print("\nA. 목록 보기 — 날짜 맨 위 한 줄 · 본문 전체 폭 · 일~토 주")
            week = page.evaluate(WEEK_MEASURE)
            diary_range = week["range"]
            page.click('#weekModeSeg .seg-btn[data-weekmode="list"]')
            page.wait_for_selector("#weekView .day-card", timeout=8000)
            page.wait_for_timeout(400)
            L = page.evaluate(LIST_MEASURE)
            c.ok(L["range"] == diary_range, "목록·다이어리 보기의 주간 날짜 범위가 같다",
                 f"목록={L['range']!r} / 다이어리={diary_range!r}")
            c.ok("(일~토)" in L["range"], "목록 머리줄도 일~토로 적는다", L["range"])
            dates = [x["date"] for x in L["cards"]]
            c.ok(dates == ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"],
                 "목록 카드가 일~토 7장 (11.29~12.05)", json.dumps(dates))
            c.ok(all(x["headFirst"] for x in L["cards"]), "카드 맨 위에 날짜 줄(.dc-head)이 있다",
                 json.dumps([x["headFirst"] for x in L["cards"]]))
            c.ok(all(x["mainW"] >= x["cardW"] - 34 for x in L["cards"]), "본문이 카드 전체 폭을 쓴다",
                 json.dumps([(x["mainW"], x["cardW"]) for x in L["cards"]]))
            c.ok(all(x["mainLeft"] - x["cardLeft"] <= 16 for x in L["cards"]), "본문이 카드 왼쪽부터 시작한다",
                 json.dumps([(x["mainLeft"], x["cardLeft"]) for x in L["cards"]]))
            c.ok(not any(x["bigNumLeftCol"] for x in L["cards"]), "왼쪽 날짜 열(.dc-num)이 없어졌다")
            c.ok(L["cards"][1]["dateText"].startswith("11.30 (월)"), "날짜가 ‘11.30 (월)’로 한 줄에 보인다",
                 L["cards"][1]["dateText"])
            c.ok(L["styles"] and L["styles"]["wordBreak"] == "keep-all", "본문이 단어 중간에서 끊기지 않게 keep-all",
                 json.dumps(L["styles"], ensure_ascii=False))
            c.ok(L["splitWord"] and L["splitWord"]["rects"] == 1, "‘마무리’가 한 줄에 붙어 그려진다",
                 json.dumps(L["splitWord"], ensure_ascii=False))
            page.screenshot(path=str(SHOT / "test_v141_list.png"))
            page.locator("#weekView .day-card").nth(1).screenshot(path=str(SHOT / "test_v141_list_card.png"))

            print("\nB. 주간 다이어리 — 종이 폭 900px · 사진이 글자를 안 가림")
            page.click('#weekModeSeg .seg-btn[data-weekmode="diary"]')
            page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
            page.wait_for_timeout(700)
            m = page.evaluate(WEEK_MEASURE)
            c.ok(abs(m["paperW"] - 900) <= 6, "처음 연 주간 종이 폭 900px", f"{m['paperW']}")
            # ○월 메모 장을 다녀온 뒤 (사용자가 겪은 순서)
            page.evaluate("async () => { await NurungjiTest.goDiaryMemo(2026, 12); }")
            page.wait_for_timeout(600)
            page.click('.tab[data-view="week"]')
            page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
            page.wait_for_timeout(800)
            m2 = page.evaluate(WEEK_MEASURE)
            c.ok(abs(m2["paperW"] - 900) <= 6 and m2["label"] == "100%",
                 "○월 메모 장을 다녀와도 종이 900px·100% (찌그러지지 않음)",
                 f"{m2['paperW']}px {m2['label']}")
            c.ok(m2["scrollW"] > m2["clientW"] + 300, "폰 세로에서도 좌우로 밀어 본다",
                 f"{m2['scrollW']} / {m2['clientW']}")
            c.ok(min(x["cellW"] for x in m2["cells"]) >= 200, "날짜 칸 폭 200px 이상",
                 json.dumps(sorted(x["cellW"] for x in m2["cells"])[:3]))
            bad_area = [x for x in m2["cells"] if x["areaOverText"]]
            c.ok(not bad_area, "날짜 칸에 사진 전용 영역(.wd-pharea)이 없다 — 칸 전체가 스케치북", json.dumps(bad_area[:2], ensure_ascii=False))
            out = [x for x in m2["cells"] if x["outCell"]]
            c.ok(not out, "모든 사진이 날짜 칸 안에 있다", json.dumps(out[:3], ensure_ascii=False))
            pcs = {x["date"]: x for x in m2["photoCells"]}
            c.ok("2026-12-01" in pcs and "2026-12-05" in pcs, "12.01·12.05 칸에 사진이 있다",
                 json.dumps(list(pcs)))
            for d in ("2026-12-01", "2026-12-05"):
                x = pcs.get(d, {})
                c.ok(x.get("photoTop", 10 ** 6) >= x.get("cellTop", -10 ** 6) - 1
                     and x.get("photoTop", 0) <= x.get("cellBottom", 0),
                     f"{d[5:]} 사진이 칸 안에 있다",
                     f"칸={x.get('cellTop')}~{x.get('cellBottom')} 사진위={x.get('photoTop')}")
            c.ok(all(v <= 0.6 for x in pcs.values() for v in x.get("clip", [])),
                 "계좌 카드 숫자가 잘리지 않는다", json.dumps([x for x in pcs.values() if x.get("clip")]))
            page.screenshot(path=str(SHOT / "test_v141_week.png"))
            page.locator('#wdPage .wd-day[data-date="2026-12-01"]').screenshot(path=str(SHOT / "test_v141_cell_1201.png"))
            page.locator('#wdPage .wd-day[data-date="2026-12-05"]').screenshot(path=str(SHOT / "test_v141_cell_1205.png"))

            # PDF 도 같은 구조
            pdf = page.evaluate("""async () => {
                await NurungjiTest.buildWeekPrintHere();
                const host = document.querySelector('#yearPrint');
                host.setAttribute('style', 'display:block;position:absolute;left:-20000px;top:0;width:auto');
                const cell = document.querySelector('#yearPrint .yw-day[data-date="2026-12-01"]');
                const area = cell ? cell.querySelector('.yw-pharea') : null;
                const inner = cell ? cell.querySelector('.yw-dinner') : null;
                const ph = cell ? cell.querySelector('.yw-ph') : null;
                const r = el => el ? el.getBoundingClientRect() : null;
                const A = r(area), I = r(inner), P = r(ph), C = r(cell);
                return { hasArea: !!area, areaH: A ? Math.round(A.height) : 0,
                         innerBottom: I ? Math.round(I.bottom) : null,
                         photoTop: P ? Math.round(P.top) : null,
                         photoBottom: P ? Math.round(P.bottom) : null,
                         cellTop: C ? Math.round(C.top) : null,
                         cellBottom: C ? Math.round(C.bottom) : null };
            }""")
            c.ok(not pdf["hasArea"], "PDF 날짜 칸에도 사진 전용 영역이 없다 (화면과 같은 스케치북)",
                 json.dumps(pdf, ensure_ascii=False))
            c.ok(pdf["photoTop"] is None or (pdf["photoTop"] >= pdf["cellTop"] - 1
                 and pdf["photoBottom"] <= pdf["cellBottom"] + 1),
                 "PDF 사진도 날짜 칸 안에 찍힌다", json.dumps(pdf, ensure_ascii=False))
            page.evaluate("() => NurungjiTest.clearYearPrint()")

            print("\nC. 주간 MEMO 칸 — 칸에서 쓰기 · 월 메모 장이 대신 열리지 않음")
            before_page = page.evaluate("() => NurungjiTest.weekDebug().page")
            page.locator("#wdPage .wd-wm-body").click(position={"x": 60, "y": 60})
            page.wait_for_timeout(300)
            after = page.evaluate("""() => ({ page: NurungjiTest.weekDebug().page,
                focused: document.activeElement === document.querySelector('#wdPage .wd-wm-input'),
                title: (document.querySelector('#viewTitle')||{}).textContent,
                view: NurungjiTest.debugState().view })""")
            c.ok(after["page"] == "week" and after["view"] == "week", "MEMO 칸을 눌러도 주간 장 그대로",
                 json.dumps(after, ensure_ascii=False))
            c.ok(after["focused"], "칸을 누르면 그 자리에서 글을 쓴다", json.dumps(after, ensure_ascii=False))
            c.ok("주차" in (after["title"] or ""), "머리줄은 주간(11월 5주차) 그대로", after["title"])
            text = "v1.4.1 확인 · 주간 메모는 칸에서"
            page.keyboard.type(text, delay=6)
            page.wait_for_timeout(700)
            saved = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            c.ok((saved or "").strip() == text, "쓴 글이 그 주 일요일 기록에 저장된다", f"{saved!r}")
            page.evaluate("() => document.activeElement && document.activeElement.blur()")
            page.wait_for_timeout(300)
            page.click('.tab[data-view="week"]')
            page.wait_for_timeout(700)
            page.screenshot(path=str(SHOT / "test_v141_memo_cell.png"))
            page.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "test_v141_memo_cell_only.png"))

            # 'memo' 색인 → 월별 메모 화면 (주간 탭 안의 월 메모 장이 아니라)
            page.evaluate("() => { const b = document.querySelector('#wdPage .wd-tab[data-m=\"memo\"]'); if (b) b.click(); }")
            page.wait_for_timeout(900)
            mv = page.evaluate("""() => { const ds = NurungjiTest.debugState();
                const on = Array.from(document.querySelectorAll('.tab')).filter(t => t.classList.contains('on')).map(t => t.dataset.view);
                const title = (document.querySelector('#viewTitle')||{}).textContent;
                return { view: ds.view, on, title,
                         memoVisible: !document.querySelector('#memoView').classList.contains('hidden'),
                         dayVisible: !document.querySelector('#weekDiary').classList.contains('hidden') }; }""")
            c.ok(mv["view"] == "memo" and mv["memoVisible"], "memo 색인은 월별 메모 화면을 연다",
                 json.dumps(mv, ensure_ascii=False))
            c.ok(mv["on"] == ["memo"], "상단 탭도 ‘월별 메모’가 선택된다 (주간 아님)",
                 json.dumps(mv["on"]))
            c.ok("12월 메모" in (mv["title"] or ""), "머리줄이 ○월 메모로 바뀐다", mv["title"])
            c.ok(not mv["dayVisible"], "주간 탭 안에 월 메모 장이 겹쳐 뜨지 않는다", json.dumps(mv, ensure_ascii=False))
            c.ok(page.locator("#memoMonths .memo-pill.on").count() >= 1 and "12월" in (page.text_content("#memoMonths .memo-pill.on") or ""),
                 "월별 메모에서 12월이 선택되어 있다", page.text_content("#memoMonths") or "")
            page.screenshot(path=str(SHOT / "test_v141_month_memo.png"))

            print("\nD. 캐시·탭 상태 단일화 — 새 버전 파일을 새로 받고, 월별 메모에 주간 도구가 없다")
            html = (WWW / "index.html").read_text(encoding="utf-8")
            ver = re.search(r'versionName = "([^"]+)"',
                            (ROOT / "app/build.gradle.kts").read_text(encoding="utf-8")).group(1)
            c.ok("app.js?v=%s" % ver in html and "styles.css?v=%s" % ver in html and "sync.js?v=%s" % ver in html,
                 "index.html 이 app.js·styles.css·sync.js 를 ?v=%s 로 부른다" % ver)
            main_kt = (ROOT / "app/src/main/java/com/nurungji/weeklydiary/MainActivity.kt").read_text(encoding="utf-8")
            c.ok("LOAD_NO_CACHE" in main_kt and "clearCache(true)" in main_kt,
                 "WebView 가 캐시를 쓰지 않고 시작할 때 비운다")
            tools_off = page.evaluate("""() => ({
                weekBar: document.querySelector('#weekBar').classList.contains('hidden'),
                weekZoom: document.querySelector('#weekZoom').classList.contains('hidden'),
                photoBar: document.querySelector('#wdPhotoBar').classList.contains('hidden'),
                memo: !document.querySelector('#memoView').classList.contains('hidden') })""")
            c.ok(tools_off["weekBar"] and tools_off["weekZoom"] and tools_off["photoBar"] and tools_off["memo"],
                 "월별 메모 화면에는 주간 도구(다이어리/목록·확대·사진 배치)가 없다",
                 json.dumps(tools_off, ensure_ascii=False))
            page.evaluate("async () => { await NurungjiTest.goDiaryMemo(2026, 12); }")
            page.wait_for_timeout(700)
            sheet = page.evaluate("""() => ({
                on: Array.from(document.querySelectorAll('.tab.on')).map(t => t.dataset.view),
                weekBar: document.querySelector('#weekBar').classList.contains('hidden'),
                weekZoom: document.querySelector('#weekZoom').classList.contains('hidden'),
                title: (document.querySelector('#viewTitle')||{}).textContent })""")
            c.ok(sheet["on"] == ["memo"] and sheet["weekBar"] and sheet["weekZoom"],
                 "○월 메모 장이면 탭도 월별 메모, 주간 도구는 숨긴다", json.dumps(sheet, ensure_ascii=False))
            page.click('.tab[data-view="week"]')
            page.wait_for_timeout(600)
            back = page.evaluate("""() => ({ on: Array.from(document.querySelectorAll('.tab.on')).map(t => t.dataset.view),
                hasGrid: !!document.querySelector('#wdPage .wd-grid'),
                weekBar: document.querySelector('#weekBar').classList.contains('hidden') })""")
            c.ok(back["on"] == ["week"] and back["hasGrid"] and not back["weekBar"],
                 "주간 탭을 누르면 주간 장으로 돌아온다", json.dumps(back, ensure_ascii=False))
            c.ok(len(errors) == 0, "앱 오류(콘솔 예외) 없음", "; ".join(errors[:3]))
            browser.close()
    finally:
        httpd.shutdown()
    return 0 if c.summary() else 1


if __name__ == "__main__":
    raise SystemExit(main())
