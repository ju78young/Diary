#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.4.1 외부 체크리스트 5종 실측 — 코드 확인 + Playwright 재현 (v1.4.2 점검)

    python3 tools/test_v141_checklist.py

1. 확대 70% + 🖼️ 사진 배치 ON → memo 색인 → 주간 복귀 (모드·툴바·종이 폭)
2. 월 경계 주(11.29 ~ 12.5)에서 ‹ / › 왕복 (주 중복·건너뜀, MEMO 키, ⚡ 충전 합계)
3. 날짜 칸 사진을 최대로 키우고 끝으로 민 뒤 배치 종료 (영역·글자·계좌 카드 클램핑)
4. 주간 MEMO 칸 한글 장문 IME 입력 + 입력 직후 앱 종료·재실행 (커서·마지막 글자·저장)
5. Android clearCache(true) + LOAD_NO_CACHE 가 구글 토큰/로그인 세션을 지우지 않는지 (코드)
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
PORT = 8955
sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402
from test_week_v141 import EXTRA_SEED  # noqa: E402

WEEK_SUN = "2026-11-29"

STATE_JS = r"""() => {
  const q = s => document.querySelector(s);
  return {
    debug: NurungjiTest.weekDebug(),
    label: (q('#wzLabel') || {}).textContent || '',
    paper: Math.round(q('#wdPage').getBoundingClientRect().width * 10) / 10,
    photoBtn: (q('#wzPhoto') || {}).textContent || '',
    photoPressed: q('#wzPhoto') ? q('#wzPhoto').getAttribute('aria-pressed') : '',
    photoBar: q('#wdPhotoBar') ? !q('#wdPhotoBar').classList.contains('hidden') : null,
    weekBar: q('#weekBar') ? !q('#weekBar').classList.contains('hidden') : null,
    zoomBar: q('#weekZoom') ? !q('#weekZoom').classList.contains('hidden') : null,
    cls: q('#weekDiary').className,
    range: (q('#viewRange') || {}).textContent || '',
    tabsOn: Array.from(document.querySelectorAll('.tab.on')).map(t => t.dataset.view),
    memoKey: (q('#wdPage .wd-wm') || { dataset: {} }).dataset.week || '',
    week: q('#wdPage').dataset.week || '',
    dates: Array.from(document.querySelectorAll('#wdPage .wd-day')).map(c => c.dataset.date),
    ev: Array.from(document.querySelectorAll('#wdPage .wd-day .wd-ev')).map(e => ({
      d: e.closest('.wd-day').dataset.date, t: e.textContent }))
  };
}"""

CELL_MEASURE = r"""date => {
  const cell = document.querySelector('#wdPage .wd-day[data-date="' + date + '"]');
  if (!cell) return { found: false };
  const phs = Array.from(cell.querySelectorAll('.wd-ph'));
  const area = cell.querySelector('.wd-pharea');
  const inner = cell.querySelector('.wd-dinner');
  const acc = cell.querySelector('.accq');
  const cr = cell.getBoundingClientRect();
  const ar = area ? area.getBoundingClientRect() : null;
  const ir = inner ? inner.getBoundingClientRect() : null;
  const accr = acc ? acc.getBoundingClientRect() : null;
  const hit = (a, b) => a.left < b.right - 0.6 && b.left < a.right - 0.6 && a.top < b.bottom - 0.6 && b.top < a.bottom - 0.6;
  // 본문(.wd-dinner)은 overflow:hidden — 그 밖으로 흘러나온 글자 사각형은 화면에 보이지 않는다.
  // 보이는 부분만 남겨 사진과 겹치는지 본다.
  const visible = r => {
    if (!ir) return r;
    const L = Math.max(r.left, ir.left), T = Math.max(r.top, ir.top);
    const R = Math.min(r.right, ir.right), B = Math.min(r.bottom, ir.bottom);
    return { left: L, top: T, right: R, bottom: B };
  };
  const out = [];
  let overText = 0, overAcc = 0, outArea = 0, outCell = 0;
  const textEls = Array.from(cell.querySelectorAll('.wd-line, .wd-memo, .wd-meal, .wd-note, .wd-phone'));
  phs.forEach(el => {
    const r = el.getBoundingClientRect();
    textEls.forEach(t => {
      const v = visible(t.getBoundingClientRect());
      if (v.right - v.left > 2 && v.bottom - v.top > 2 && hit(r, v)) overText++;
    });
    if (accr && hit(r, accr)) overAcc++;
    if (ar && (r.top < ar.top - 0.6 || r.bottom > ar.bottom + 0.6 || r.left < ar.left - 0.6 || r.right > ar.right + 0.6)) outArea++;
    if (r.left < cr.left - 0.6 || r.right > cr.right + 0.6 || r.top < cr.top - 0.6 || r.bottom > cr.bottom + 0.6) outCell++;
    out.push({ pid: el.dataset.pid, x: Math.round(r.left * 10) / 10, y: Math.round(r.top * 10) / 10,
               w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10,
               lu: el.dataset.lu, lx: el.dataset.lx, ly: el.dataset.ly, lw: el.dataset.lw,
               free: el.classList.contains('ph-free') });
  });
  const darea = cell.querySelector('.wd-darea');
  const dar = darea ? darea.getBoundingClientRect() : null;
  return { found: true, photos: out, count: phs.length,
           area: ar ? { t: Math.round(ar.top * 10) / 10, b: Math.round(ar.bottom * 10) / 10,
                        h: Math.round(ar.height * 10) / 10, styleH: area.getAttribute('style') } : null,
           darea: dar ? { t: Math.round(dar.top * 10) / 10, b: Math.round(dar.bottom * 10) / 10,
                          h: Math.round(dar.height * 10) / 10 } : null,
           innerBottom: ir ? Math.round(ir.bottom * 10) / 10 : null,
           accTop: accr ? Math.round(accr.top * 10) / 10 : null,
           cell: { l: cr.left, r: cr.right, t: cr.top, b: cr.bottom },
           overText, overAcc, outArea, outCell };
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


def date_of(ds):
    import datetime
    return datetime.date.fromisoformat(ds)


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

            # ============================================================
            print("\n1. 확대 70% + 🖼️ 사진 배치 ON → memo 색인 → 주간 복귀")
            page.evaluate("() => NurungjiTest.weekZoomTo(0.7)")
            page.wait_for_timeout(400)
            s = page.evaluate(STATE_JS)
            c.ok(abs(s["paper"] - 630) <= 3 and s["label"] == "70%",
                 "70%에서 종이 폭 630px (900×0.7)·라벨 70%", f"{s['paper']}px {s['label']}")
            page.click("#wzPhoto")
            page.wait_for_timeout(500)
            s = page.evaluate(STATE_JS)
            c.ok(s["debug"]["photoMode"] and s["photoBar"] and s["photoBtn"] == "🖼️ 배치 중",
                 "사진 배치가 켜진다 (아래 바 보임·단추 ‘배치 중’)",
                 json.dumps({"photoBtn": s["photoBtn"], "photoBar": s["photoBar"], "photoMode": s["debug"]["photoMode"]}, ensure_ascii=False))
            c.ok("photo-mode" in s["cls"] and s["debug"]["zoom"] == 0.7 and abs(s["paper"] - 630) <= 3,
                 "배치 중에도 확대 70%·종이 630px 그대로", f"{s['paper']} {s['debug']['zoom']}")
            # 사진 하나를 골라 둔 채로 memo 색인을 누른다 (선택 상태가 남는지)
            page.locator('#wdPage .wd-ph[data-date="2026-12-01"]').first.click()
            page.wait_for_timeout(300)
            sel_before = page.evaluate("() => NurungjiTest.photoDebug().sel")
            page.evaluate("() => document.querySelector('#wdPage .wd-tab[data-m=\"memo\"]').click()")
            page.wait_for_timeout(1100)
            s = page.evaluate(STATE_JS)
            c.ok(s["debug"]["view"] == "memo" and s["tabsOn"] == ["memo"],
                 "memo 색인 → 월별 메모 화면(탭도 월별 메모)", json.dumps(s["tabsOn"]))
            c.ok(not s["photoBar"] and not s["debug"]["photoMode"] and not s["weekBar"] and not s["zoomBar"],
                 "월별 메모로 갈 때 사진 배치·주간 도구가 함께 꺼지고 숨는다",
                 json.dumps({k: s[k] for k in ("photoBar", "weekBar", "zoomBar")}, ensure_ascii=False))
            page.click('.tab[data-view="week"]')
            page.wait_for_timeout(1100)
            s = page.evaluate(STATE_JS)
            c.ok(s["debug"]["view"] == "week" and s["debug"]["page"] == "week" and s["debug"]["hasGrid"],
                 "주간 탭 복귀 — 주간 다이어리 장이 그려진다")
            c.ok(not s["debug"]["photoMode"] and not s["photoBar"] and s["photoBtn"] == "🖼️ 사진 배치"
                 and s["photoPressed"] == "false" and "photo-mode" not in s["cls"],
                 "복귀 뒤 사진 배치는 꺼진 상태(단추·아래 바·클래스 정상)",
                 json.dumps({k: s[k] for k in ("photoBtn", "photoPressed", "photoBar", "cls")}, ensure_ascii=False))
            c.ok(s["weekBar"] and s["zoomBar"] and s["debug"]["zoom"] == 0.7 and abs(s["paper"] - 630) <= 3,
                 "복귀 뒤 툴바(다이어리/목록·확대) 보이고 70%·종이 630px 유지",
                 f"bar={s['weekBar']}/{s['zoomBar']} paper={s['paper']} zoom={s['debug']['zoom']}")
            page.evaluate("() => NurungjiTest.weekZoomTo(1)")
            page.wait_for_timeout(500)
            s = page.evaluate(STATE_JS)
            c.ok(abs(s["paper"] - 900) <= 3 and s["label"] == "100%",
                 "확대 100%로 올리면 종이 900px", f"{s['paper']}px {s['label']}")
            c.ok(page.locator("#wdPage .wd-ph.sel").count() == 0,
                 "복귀 뒤 예전 사진 선택 표시가 남지 않는다", f"sel={sel_before!r}")
            page.screenshot(path=str(SHOT / "chk_v142_1_back_week.png"))

            # ============================================================
            print("\n2. 월 경계 주(11.29 ~ 12.5)에서 ‹ / › 왕복")
            s = page.evaluate(STATE_JS)
            c.ok(s["dates"][0] == "2026-11-29" and s["dates"][-1] == "2026-12-05" and len(s["dates"]) == 7,
                 "기준 주가 11.29(일)~12.05(토) 7칸", f"{s['dates'][0]}~{s['dates'][-1]}")
            c.ok(s["memoKey"] == WEEK_SUN and s["week"] == WEEK_SUN,
                 "MEMO 칸 키가 그 주 일요일(11.29)", s["memoKey"])
            ev = {x["d"]: x["t"] for x in s["ev"]}
            c.ok(ev.get("2026-11-30", "") == "⚡11월 합계 9,400원",
                 "월 말일(11.30) 칸에 ⚡11월 합계 9,400원 (7,000+2,400)", ev.get("2026-11-30", ""))
            base_ev = dict(ev)
            # 앞으로 6주 — 주가 7일씩 이어지고 겹치지 않는지
            fwd = []
            prev = s
            duplicate = []
            gap_bad = []
            for i in range(6):
                page.click("#navNext")
                page.wait_for_timeout(750)
                cur = page.evaluate(STATE_JS)
                fwd.append(cur)
                import datetime
                d0 = datetime.date.fromisoformat(prev["dates"][0])
                d1 = datetime.date.fromisoformat(cur["dates"][0])
                if (d1 - d0).days != 7:
                    gap_bad.append((prev["dates"][0], cur["dates"][0], (d1 - d0).days))
                if cur["dates"][0] in [x["dates"][0] for x in fwd[:-1]] or cur["dates"][0] == WEEK_SUN:
                    duplicate.append(cur["dates"][0])
                prev = cur
            c.ok(not gap_bad, "› 로 넘어간 주가 모두 정확히 7일 뒤에서 시작 (건너뜀 없음)",
                 json.dumps(gap_bad, ensure_ascii=False))
            c.ok(not duplicate, "› 로 넘어간 주의 시작일이 겹치지 않는다", json.dumps(duplicate))
            c.ok(all(x["memoKey"] == x["dates"][0] for x in fwd),
                 "넘어간 주마다 MEMO 키가 그 주 일요일과 같다",
                 json.dumps([(x["memoKey"], x["dates"][0]) for x in fwd]))
            got_back = []
            for i in range(6):
                page.click("#navPrev")
                page.wait_for_timeout(750)
                cur = page.evaluate(STATE_JS)
                got_back.append(cur["dates"][0])
            c.ok(got_back == [x["dates"][0] for x in reversed(fwd)][1:] + [WEEK_SUN] and got_back[-1] == WEEK_SUN,
                 "‹ 로 되돌아온 주가 나간 순서의 정확한 역순 (중복·건너뜀 없음)",
                 json.dumps(got_back))
            s = page.evaluate(STATE_JS)
            ev2 = {x["d"]: x["t"] for x in s["ev"]}
            c.ok(ev2 == base_ev and s["memoKey"] == WEEK_SUN,
                 "왕복 뒤 11.29 주의 ⚡ 배지(11월 합계)·MEMO 키가 그대로",
                 json.dumps(ev2, ensure_ascii=False))
            # 한 주 더 뒤로(11.22 주) 갔다가 다시 오기 — 월 시작 경계
            page.click("#navPrev")
            page.wait_for_timeout(750)
            back = page.evaluate(STATE_JS)
            page.click("#navNext")
            page.wait_for_timeout(750)
            again = page.evaluate(STATE_JS)
            c.ok(back["dates"][0] < WEEK_SUN and again["dates"][0] == WEEK_SUN,
                 "‹ 로 11월 이전 주에 갔다가 › 로 11.29 주에 정확히 돌아온다",
                 f"{back['dates'][0]} → {again['dates'][0]}")
            # MEMO 글이 주마다 섞이지 않는지
            page.locator("#wdPage .wd-wm-body").click(position={"x": 60, "y": 50})
            page.wait_for_timeout(250)
            note = "월경계 확인 · 11.29 주 메모"
            page.keyboard.insert_text(note)
            page.wait_for_timeout(650)
            page.evaluate("() => document.activeElement && document.activeElement.blur()")
            page.wait_for_timeout(350)
            page.click("#navNext")
            page.wait_for_timeout(750)
            nxt_key = page.evaluate(STATE_JS)["memoKey"]
            nxt_note = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{nxt_key}')).note")
            c.ok((nxt_note or "") == "", "다음 주 MEMO 칸에는 앞 주 글이 따라오지 않는다", repr(nxt_note))
            page.click("#navPrev")
            page.wait_for_timeout(750)
            mine = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            shown = page.evaluate("() => document.querySelector('#wdPage .wd-wm-input').value")
            c.ok(mine == note and shown == note, "11.29 주로 돌아오면 그 주 메모가 그대로 있다",
                 f"db={mine!r} 화면={shown!r}")
            page.screenshot(path=str(SHOT / "chk_v142_2_week.png"))

            # ============================================================
            print("\n3. 날짜 칸 사진 최대 확대·끝으로 민 뒤 배치 종료")
            page.evaluate("() => NurungjiTest.weekZoomTo(1)")
            page.wait_for_timeout(400)
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(500)
            ph = page.locator('#wdPage .wd-ph[data-date="2026-12-01"]').first
            ph.click()
            page.wait_for_timeout(250)
            for i in range(10):
                page.click("#wpbLarge")
                page.wait_for_timeout(110)
            grew = page.evaluate(CELL_MEASURE, "2026-12-01")
            page.screenshot(path=str(SHOT / "chk_v142_3_before_done.png"))
            # 선택한 사진을 오른쪽 아래로 크게 민다
            box = ph.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] / 2 + 700, box["y"] + box["height"] / 2 + 700, steps=14)
            page.mouse.up()
            page.wait_for_timeout(400)
            pushed = page.evaluate(CELL_MEASURE, "2026-12-01")
            print("    키운 뒤:", json.dumps(grew["photos"], ensure_ascii=False))
            print("    민 뒤  :", json.dumps(pushed["photos"], ensure_ascii=False))
            c.ok(grew["count"] == 1 and grew["photos"][0]["free"],
                 "사진을 최대까지 키우면 자유 배치 상자가 된다", json.dumps(grew["photos"], ensure_ascii=False))
            c.ok(grew["outArea"] == 0 and grew["outCell"] == 0 and grew["overText"] == 0 and grew["overAcc"] == 0,
                 "배치 중(영역 넓을 때)에도 칸·글자·계좌 카드 밖으로 안 나감",
                 json.dumps({k: grew[k] for k in ("outArea", "outCell", "overText", "overAcc")}))
            c.ok(pushed["photos"][0]["lx"] != grew["photos"][0]["lx"]
                 or pushed["photos"][0]["ly"] != grew["photos"][0]["ly"],
                 "끌어서 끝으로 밀면 자리가 바뀐다",
                 f"{grew['photos'][0]['lx']},{grew['photos'][0]['ly']} → {pushed['photos'][0]['lx']},{pushed['photos'][0]['ly']}")
            page.click("#wpbDone")          # 배치 종료 — 사진 영역이 본문 절반으로 줄어든다
            page.wait_for_timeout(900)
            done = page.evaluate(CELL_MEASURE, "2026-12-01")
            s = page.evaluate(STATE_JS)
            print("    종료 뒤:", json.dumps({k: done[k] for k in ("photos", "area", "innerBottom", "accTop", "overText", "overAcc", "outArea", "outCell")}, ensure_ascii=False))
            c.ok(not s["debug"]["photoMode"] and not s["photoBar"] and s["photoBtn"] == "🖼️ 사진 배치",
                 "배치가 종료된다 (단추·아래 바 정상)", json.dumps({k: s[k] for k in ("photoBtn", "photoBar")}, ensure_ascii=False))
            c.ok(done["outArea"] == 0, "종료 뒤 사진이 사진 영역(.wd-pharea) 안에 완전히 들어온다",
                 json.dumps(done["photos"], ensure_ascii=False))
            c.ok(done["outCell"] == 0, "종료 뒤 사진이 날짜 칸 밖으로 넘치지 않는다", json.dumps(done["cell"]))
            c.ok(done["overText"] == 0, "종료 뒤 사진이 일기·일정 글자를 하나도 가리지 않는다", str(done["overText"]))
            c.ok(done["overAcc"] == 0, "종료 뒤 사진이 계좌 카드를 가리지 않는다", str(done["overAcc"]))
            c.ok(done["accTop"] is None or (done["area"] and done["area"]["b"] <= done["accTop"] + 0.6),
                 "사진 영역 아래 끝이 계좌 카드 위에 머문다",
                 f"areaBottom={done['area'] and done['area']['b']} accTop={done['accTop']}")
            c.ok(done["area"] and done["darea"] and done["area"]["h"] <= done["darea"]["h"] * 0.62
                 and done["area"]["b"] <= done["darea"]["b"] + 0.6,
                 "종료 뒤 사진 영역이 본문 영역의 절반 남짓으로 줄고 그 안에 머문다",
                 f"areaH={done['area'] and done['area']['h']} dareaH={done['darea'] and done['darea']['h']}")
            # 저장된 좌표는 그대로 (다시 배치 모드를 켜면 키운 자리로 돌아온다)
            saved = page.evaluate("""async () => { const d = await NurungjiTest.getDay('2026-12-01');
                const p = (d.photos || []).find(x => x.id === 'p-v141-a');
                return p ? p.layout : null; }""")
            c.ok(bool(saved) and saved.get("u") == "w",
                 "배치를 끈 뒤에도 사진 자리(layout)가 기록에 남는다", json.dumps(saved, ensure_ascii=False))
            # 저장값이 아주 클 때(예전 기록·다른 화면에서 저장)도 클램핑되는지 — 최악값을 바로 심어 확인
            page.evaluate("""async () => {
                await NurungjiTest.setPhotoLayout('2026-12-01', 'p-v141-a', {x: 0, y: 300, w: 100, h: 250, u: 'w'});
            }""")
            page.wait_for_timeout(900)
            worst = page.evaluate(CELL_MEASURE, "2026-12-01")
            c.ok(worst["outArea"] == 0 and worst["overText"] == 0 and worst["overAcc"] == 0,
                 "저장값이 100%·y=300 같은 최악값이어도 영역·글자·계좌 카드 안으로 클램핑",
                 json.dumps({k: worst[k] for k in ("outArea", "overText", "overAcc")}))
            page.locator('#wdPage .wd-day[data-date="2026-12-01"]').screenshot(path=str(SHOT / "chk_v142_3_cell_after_done.png"))

            # ============================================================
            print("\n4. 주간 MEMO 칸 한글 장문 IME 입력 + 입력 직후 앱 종료·재실행")
            # 이전 테스트에서 쓴 메모를 지우고 빈 칸에서 시작
            page.evaluate("async () => { const d = await NurungjiTest.getDay('2026-11-29'); d.weekMemo = { note: '', photos: [] }; await NurungjiTest.putDay(d); }")
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)
            page.locator("#wdPage .wd-wm-body").click(position={"x": 60, "y": 50})
            page.wait_for_timeout(250)
            page.evaluate("""() => {
                const ta = document.querySelector('#wdPage .wd-wm-input');
                const n = ta.value.length; ta.focus(); ta.setSelectionRange(n, n);
                window.__ta = ta;
                window.__composing = 0; window.__composeEvents = 0;
                window.__ta.addEventListener('compositionstart', () => { window.__composing++; window.__composeEvents++; });
                window.__ta.addEventListener('compositionend', () => { window.__composing--; window.__composeEvents++; });
            }""")
            cdp = ctx.new_cdp_session(page)
            chunks = [
                "아침 7시 기상, 오전 근무조 장비 점검하고 방송 사고 없이 마무리.",
                "점심에는 김치찌개 먹고 오후에 회의 자료 정리, 보고서 초안 작성.",
                "저녁에는 아내와 산책하고 누룽지 산책 두 번, 내일 일정 확인까지."
            ]
            typed = ""
            cursor_ok = True
            same_node = True
            detail = []
            for ch in chunks:
                # 한글 IME 조합 → 확정 (compositionstart/update/end + input)
                cdp.send("Input.imeSetComposition", {"text": ch[:2], "selectionStart": 0, "selectionEnd": 0})
                page.wait_for_timeout(40)
                cdp.send("Input.insertText", {"text": ch})
                page.wait_for_timeout(80)
                typed += ch
                st = page.evaluate("""() => { const ta = document.querySelector('#wdPage .wd-wm-input');
                    return { v: ta ? ta.value : null, sel: ta ? ta.selectionStart : -1,
                             same: ta === window.__ta, comp: window.__composing,
                             events: window.__composeEvents, focused: document.activeElement === ta }; }""")
                same_node = same_node and st["same"]
                cursor_ok = cursor_ok and st["sel"] == len(st["v"] or "") and st["v"] == typed
                detail.append(st)
            c.ok(same_node, "입력 중 화면이 다시 그려지지 않는다 (같은 입력칸 유지) → 커서가 튀지 않는다",
                 json.dumps(detail[-1], ensure_ascii=False))
            c.ok(cursor_ok, "IME 조합·확정을 거쳐도 커서가 늘 글 끝에 있고 글자가 빠지지 않는다",
                 json.dumps(detail[-1], ensure_ascii=False))
            c.ok(detail[-1]["events"] >= 6 and detail[-1]["comp"] == 0,
                 "compositionstart/end 가 짝을 이뤄 처리된다", json.dumps(detail[-1], ensure_ascii=False))
            # 자동 저장(350ms) 뒤 기록 확인
            page.wait_for_timeout(700)
            saved = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            c.ok(saved == typed, "입력을 멈추면 350ms 안에 그 주 일요일 기록에 전문이 저장된다", f"{saved!r}")
            # 마지막 글자를 넣고 곧바로 앱 종료(새로 고침) — v1.4.1에서 통째로 사라지던 자리
            last = "마지막 문장까지 저장되는지 확인."
            cdp.send("Input.insertText", {"text": last})
            page.wait_for_timeout(15)
            page.reload(wait_until="load")          # 곧바로 종료·재실행
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)
            saved2 = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            shown2 = page.evaluate("() => document.querySelector('#wdPage .wd-wm-input').value")
            c.ok(saved2 == typed + last, "입력 직후 앱을 닫아도 마지막 글자까지 저장된다 (v1.4.2)", f"{saved2[-20:]!r}")
            c.ok(shown2 == typed + last, "다시 연 주간 장에 그 글이 그대로 보인다", f"{shown2[-20:]!r}")
            # pagehide 로도 밀어 넣는지 (앱이 화면에서 가려질 때)
            page.locator("#wdPage .wd-wm-body").click(position={"x": 60, "y": 50})
            page.wait_for_timeout(200)
            page.evaluate("() => { const ta = document.querySelector('#wdPage .wd-wm-input'); ta.focus(); const n = ta.value.length; ta.setSelectionRange(n, n); }")
            cdp = ctx.new_cdp_session(page)
            tail = " pagehide에서도 저장."
            cdp.send("Input.insertText", {"text": tail})
            page.wait_for_timeout(20)
            page.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")  # visible 상태 — 저장하면 안 됨
            page.wait_for_timeout(150)
            mid = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            page.evaluate("() => window.dispatchEvent(new PageTransitionEvent('pagehide'))")
            page.wait_for_timeout(300)
            hid = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            c.ok(hid == typed + last + tail, "pagehide 에서 미저장 글을 기록에 넣는다", f"{hid[-20:]!r}")
            page.screenshot(path=str(SHOT / "chk_v142_4_memo.png"))

            # ============================================================
            print("\n5. Android clearCache(true)·LOAD_NO_CACHE 와 구글 토큰 (코드 확인)")
            main_kt = (ROOT / "app/src/main/java/com/nurungji/weeklydiary/MainActivity.kt").read_text(encoding="utf-8")
            google_kt = (ROOT / "app/src/main/java/com/nurungji/weeklydiary/GoogleAccount.kt").read_text(encoding="utf-8")
            bridge_kt = (ROOT / "app/src/main/java/com/nurungji/weeklydiary/WebAppBridge.kt").read_text(encoding="utf-8")
            c.ok("s.cacheMode = WebSettings.LOAD_NO_CACHE" in main_kt and "webView.clearCache(true)" in main_kt,
                 "MainActivity 가 LOAD_NO_CACHE + 시작 시 clearCache(true) 를 쓴다")
            c.ok("getSharedPreferences(PREFS" in google_kt and 'PREFS = "nurungji_google_account"' in google_kt,
                 "구글 토큰은 SharedPreferences(nurungji_google_account)에 저장된다")
            c.ok('prefs.edit()' in google_kt and '.putString("access", token)' in google_kt,
                 "토큰은 네이티브 prefs ‘access’ 항목에 들어간다 (WebView 캐시·localStorage 아님)")
            c.ok('fun isConnected(): Boolean = !(prefs.getString("access"' in google_kt,
                 "연결 상태(isConnected)를 prefs 에서 직접 읽는다 — 캐시를 비워도 그대로")
            c.ok("CookieManager" not in main_kt and "removeAllCookies" not in main_kt
                 and "clearFormData" not in main_kt and "clearHistory" not in main_kt,
                 "쿠키·폼·방문 기록을 지우는 호출이 없다 (clearCache 는 리소스 캐시만)")
            c.ok('webView.loadUrl("file:///android_asset/www/index.html")' in main_kt,
                 "앱 화면은 file:///android_asset 에서 읽는다 — clearCache 는 이 파일을 지우지 않는다")
            c.ok("prefs.edit().clear()" in google_kt and "fun disconnect()" in google_kt,
                 "토큰 삭제는 사용자가 ‘연결 해제’(disconnect)할 때만 일어난다")
            c.ok(len(errors) == 0, "앱 오류(콘솔 예외) 없음", "; ".join(errors[:3]))

            browser.close()
    finally:
        httpd.shutdown()
    return 0 if c.summary() else 1


if __name__ == "__main__":
    sys.exit(main())
