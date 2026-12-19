#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.5.3 점검 — 주간 MEMO 칸도 날짜 칸과 같은 스케치북인가

    python3 tools/test_v153_memo_sketchbook.py

사용자 요청(12-06): "주간일지에서 메모공간있잖아 여기 입력도 똑같이 스케치북같은 모드로 해줘"
  → 주간 종이 왼쪽 위 MEMO 칸에서도 날짜 칸과 똑같이 사진을 글 위·옆·아래 어디든 놓는다.

확인하는 것
  A. 구조 — MEMO 칸에 사진 전용 영역(.wd-pharea)이 없고, 사진 레이어가 글 입력칸까지 덮는
     칸 본문 전체(inset 0)에 깔린다.
  B. 여러 장 — 사진을 몇 장 넣든 모두 보이고(+N 없음) 처음 넣은 사진은 겹치지 않는 격자로
     칸 안에 앉는다. 한 장일 때는 칸을 다 덮지 않고 아래쪽에 놓인다.
  C. 글 입력 — 칸을 누르면 사진 레이어에 가리지 않고 그 자리에서 글을 쓰고(자동 저장·다시 열기),
     사진을 톡 누르면 크게 보기(라이트박스)가 열린다.
  D. 사진 배치 — 🖼️ 사진 배치에서 끌어 글 위로 옮기면 자리(layout)가 그 주 일요일 기록에
     저장되고, 다시 열어도 그 자리 · 초기화는 자동 격자 · 크기 버튼도 먹는다 · 확대 135%에서 1:1.
  E. 화면·PDF 좌표 — 폰 360·아이패드 768·PC 1366·주간 PDF·한 달 PDF 에서 같은 비율·같은 자리.
  F. 지우기 — 라이트박스 🗑 로 메모 사진을 지우면 기록과 사진 모두에서 빠진다.
  G. 백업/동기화 — buildBackup 에 weekMemo 의 layout 이 그대로 실린다(동기화 파일도 같은 기록).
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
SHOT = ROOT / "preview_run" / "v153"
PORT = 8965

sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402

WEEK_SUN = "2026-11-29"

# 그 주 일요일 기록의 weekMemo 에 사진 n장을 심는다 (가로·세로 사진을 섞어 자동 격자의 비율까지 본다)
WM_SEED = r"""async (n) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const c = document.createElement('canvas'); c.width = 800; c.height = 600;
  const g = c.getContext('2d'); g.fillStyle = '#FFFBE6'; g.fillRect(0, 0, 800, 600);
  g.fillStyle = '#223'; g.font = '48px sans-serif'; g.fillText('메모 사진', 40, 90);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
  const thumb = await new Promise(res => {
    const u = URL.createObjectURL(blob); const im = new Image();
    im.onload = () => { const cc = document.createElement('canvas'); cc.width = 192; cc.height = 144;
      cc.getContext('2d').drawImage(im, 0, 0, 192, 144); URL.revokeObjectURL(u);
      cc.toBlob(b => res(b), 'image/jpeg', 0.7); }; im.src = u; });
  const photos = [];
  for (let i = 0; i < n; i++) {
    const portrait = i % 3 === 1;         // 세로 사진도 섞는다
    photos.push({ id: 'wm-' + i, w: portrait ? 600 : 800, h: portrait ? 900 : 600, ts: Date.now() });
  }
  const t = db.transaction(['days', 'photos'], 'readwrite');
  const days = t.objectStore('days'), ps = t.objectStore('photos');
  const q = days.get('2026-11-29');
  q.onsuccess = () => {
    const d = q.result; if (!d) return;
    d.weekMemo = { note: '이번 주는 제주 여행.\n렌터카 반납 잊지 말고\n다음 주 월요일 오전근무 확인.', photos };
    days.put(d);
  };
  photos.forEach(p => ps.put({ id: p.id, day: 'week:2026-11-29', cat: 'week', blob, thumb,
                               w: p.w, h: p.h, ts: Date.now() }));
  await new Promise(r => { t.oncomplete = r; });
  db.close(); return true;
}"""

# MEMO 칸·사진 자리 재기 (화면)
MEASURE = r"""() => {
  const q = s => document.querySelector(s);
  const cell = q('#wdPage .wd-wm');
  if (!cell) return { found: false };
  const body = cell.querySelector('.wd-wm-body');
  const layer = cell.querySelector('.wd-phlayer');
  const ta = cell.querySelector('.wd-wm-input');
  const head = cell.querySelector('.wd-memo-head');
  const rect = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x: +b.x.toFixed(2), y: +b.y.toFixed(2), w: +b.width.toFixed(2), h: +b.height.toFixed(2) }; };
  const rel = (base, el) => { if (!base || !el) return null;
    const a = base.getBoundingClientRect(), b = el.getBoundingClientRect();
    return { x: +((b.x - a.x) / a.width).toFixed(4), y: +((b.y - a.y) / a.height).toFixed(4),
             w: +(b.width / a.width).toFixed(4), h: +(b.height / a.height).toFixed(4) }; };
  const relW = (base, el) => { if (!base || !el) return null;   // 칸 폭 기준 (저장 좌표와 같은 잣대)
    const a = base.getBoundingClientRect(), b = el.getBoundingClientRect();
    return { x: +((b.x - a.x) / a.width).toFixed(4), y: +((b.y - a.y) / a.width).toFixed(4),
             w: +(b.width / a.width).toFixed(4), h: +(b.height / a.width).toFixed(4),
             bottom: +((b.bottom - a.y) / a.width).toFixed(4) }; };
  const ps = Array.from(cell.querySelectorAll('.wd-ph'));
  let overlaps = 0;
  for (let i = 0; i < ps.length; i++) for (let j = i + 1; j < ps.length; j++) {
    const a = ps[i].getBoundingClientRect(), b = ps[j].getBoundingClientRect();
    if (a.left < b.right - 0.6 && b.left < a.right - 0.6 &&
        a.top < b.bottom - 0.6 && b.top < a.bottom - 0.6) overlaps++;
  }
  const lb = layer ? layer.getBoundingClientRect() : null;
  const out = ps.filter(el => { if (!lb) return false; const a = el.getBoundingClientRect();
    return a.left < lb.left - 0.6 || a.right > lb.right + 0.6 ||
           a.top < lb.top - 0.6 || a.bottom > lb.bottom + 0.6; }).length;
  const order = Array.from(body.children).map(el => el.className);
  return {
    found: true, cell: rect(cell), body: rect(body), layer: rect(layer), head: rect(head), ta: rect(ta),
    headerRatio: (head && body) ? +(head.getBoundingClientRect().height /
                  body.getBoundingClientRect().height).toFixed(5) : null,
    hasArea: !!cell.querySelector('.wd-pharea, .yw-pharea'),
    layerInBody: !!(layer && layer.parentElement === body),
    layerIndex: layer ? order.indexOf(layer.className) : -1,
    taIndex: ta ? order.indexOf(ta.className) : -1,
    count: ps.length, more: !!cell.querySelector('.wd-phmore'),
    overlaps, out,
    autoCount: ps.filter(el => el.classList.contains('ph-auto')).length,
    photos: ps.map(el => relW(layer || cell, el)),
    photosRelCell: ps.map(el => rel(cell, el)),
    value: ta ? ta.value : null,
    focusedClass: document.activeElement ? document.activeElement.className : ''
  };
}"""

# 주간 PDF 장의 MEMO 칸 재기
PDF_MEASURE = r"""() => {
  const page = document.querySelector('#yearPrint .year-page');
  if (!page) return null;
  const cell = page.querySelector('.yw-wm');
  if (!cell) return { found: false };
  const body = cell.querySelector('.yw-wm-body');
  const layer = cell.querySelector('.yw-phlayer');
  const head = cell.querySelector('.yw-memo-head');
  const rect = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x: +b.x.toFixed(2), y: +b.y.toFixed(2), w: +b.width.toFixed(2), h: +b.height.toFixed(2) }; };
  const relW = (base, el) => { if (!base || !el) return null;
    const a = base.getBoundingClientRect(), b = el.getBoundingClientRect();
    return { x: +((b.x - a.x) / a.width).toFixed(4), y: +((b.y - a.y) / a.width).toFixed(4),
             w: +(b.width / a.width).toFixed(4), h: +(b.height / a.width).toFixed(4) }; };
  const ps = Array.from(cell.querySelectorAll('.yw-ph'));
  return {
    found: true, pageW: +page.getBoundingClientRect().width.toFixed(2),
    cell: rect(cell), body: rect(body), layer: rect(layer), head: rect(head),
    headerRatio: (head && body) ? +(head.getBoundingClientRect().height /
                  body.getBoundingClientRect().height).toFixed(5) : null,
    hasArea: !!cell.querySelector('.yw-pharea'),
    layerInBody: !!(layer && layer.parentElement === body),
    count: ps.length,
    photos: ps.map(el => relW(layer || cell, el)),
    note: (cell.querySelector('.yw-wm-note') || {}).textContent || ''
  };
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
            print("  ✓ " + name)
        else:
            self.fail.append(name + (" — " + detail if detail else ""))
            print("  ✗ " + name + (" — " + detail if detail else ""))
        return cond

    def summary(self):
        total = self.pass_n + len(self.fail)
        print("\n결과: %d/%d 통과" % (self.pass_n, total))
        for f in self.fail:
            print("  실패:", f)
        return len(self.fail) == 0


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(parents=True, exist_ok=True)
    c = Checker()
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            def load(w, h, n):
                ctx = browser.new_context(viewport={"width": w, "height": h},
                                          device_scale_factor=2 if w < 900 else 1)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.add_init_script(FIXED_DATE)
                pg.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                pg.evaluate(SEED)
                pg.wait_for_timeout(150)
                pg.evaluate(WM_SEED, n)
                pg.reload(wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                pg.wait_for_timeout(1100)
                return ctx, pg, errs

            def saved_layout(pg, pid="wm-0"):
                return pg.evaluate("""async (pid) => {
                  const w = await NurungjiTest.weekMemoDebug('2026-11-29');
                  const p = (w.photos || []).find(x => x.id === pid);
                  return p ? (p.layout || null) : 'no-photo';
                }""", pid)

            # ============================================================
            print("\nA. MEMO 칸 구조 — 날짜 칸과 같은 스케치북 (아이패드 768 · 사진 2장)")
            ctx, page, errs = load(768, 1024, 2)
            m = page.evaluate(MEASURE)
            c.ok(m["found"], "주간 장에 MEMO 칸이 있다")
            c.ok(not m["hasArea"], "MEMO 칸에 사진 전용 영역(.wd-pharea)이 없다",
                 json.dumps(m["hasArea"]))
            c.ok(m["layerInBody"], "사진 레이어가 MEMO 칸 본문(.wd-wm-body)의 바로 아래 자식")
            c.ok(m["layer"] and m["body"] and
                 abs(m["layer"]["w"] - m["body"]["w"]) <= 1 and
                 abs(m["layer"]["h"] - m["body"]["h"]) <= 1 and
                 abs(m["layer"]["x"] - m["body"]["x"]) <= 1 and
                 abs(m["layer"]["y"] - m["body"]["y"]) <= 1,
                 "레이어가 본문 전체(글 입력칸 위·옆·아래)를 덮는다",
                 json.dumps({"layer": m["layer"], "body": m["body"]}, ensure_ascii=False))
            # v1.7.7 — 입력칸은 종이색 막을 사진 전체에 깔지 않도록 '쓴 줄만큼'만 차지한다(엔터만 쳐도 희미해지지 않게).
            # 사진 레이어는 여전히 본문 전체를 덮으므로(v1.5.3) 겹침 확인은 그대로다.
            c.ok(m["ta"] and m["ta"]["h"] <= m["body"]["h"] and m["ta"]["h"] < m["body"]["h"] - 4,
                 "글 입력칸은 쓴 줄만큼만 차지해 사진을 덮지 않는다 (v1.7.7)",
                 json.dumps(m["ta"], ensure_ascii=False))
            c.ok(m["taIndex"] >= 0 and m["layerIndex"] > m["taIndex"],
                 "사진 레이어가 글 입력칸 다음에 그려져 그 위에 얹힌다",
                 json.dumps({"ta": m["taIndex"], "layer": m["layerIndex"]}))

            # ============================================================
            print("\nB. 사진 여러 장 — 모두 보이고 겹치지 않는다")
            c.ok(m["count"] == 2, "심은 사진 2장이 모두 그려진다", str(m["count"]))
            c.ok(not m["more"], "‘+N’ 가림 표시가 없다")
            c.ok(m["overlaps"] == 0, "사진끼리 겹치지 않는다", "겹친 쌍 %s" % m["overlaps"])
            c.ok(m["out"] == 0, "사진이 모두 MEMO 칸 안에 있다", str(m["out"]))
            c.ok(m["autoCount"] == 2, "처음 넣은 사진은 자동 격자(저장 좌표 없음)", str(m["autoCount"]))
            page.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "memo_2photos.png"))

            # ============================================================
            print("\nC. 글 입력 — 사진 레이어에 가리지 않고 그 자리에서 쓴다")
            page.evaluate("() => document.activeElement && document.activeElement.blur()")
            box = page.locator("#wdPage .wd-wm-body").bounding_box()
            page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.12)
            page.wait_for_timeout(300)
            m = page.evaluate(MEASURE)
            c.ok(m["focusedClass"] == "wd-wm-input", "빈 종이 자리를 누르면 글 입력칸에 초점이 간다",
                 m["focusedClass"])
            page.keyboard.type(" · 추가 한 줄", delay=8)
            page.wait_for_timeout(800)
            note = page.evaluate("async () => (await NurungjiTest.weekMemoDebug('2026-11-29')).note")
            c.ok("추가 한 줄" in note, "쓴 글이 그 주 일요일 기록에 저장된다", repr(note[-16:]))
            page.evaluate("() => document.activeElement && document.activeElement.blur()")
            page.wait_for_timeout(300)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(800)
            m = page.evaluate(MEASURE)
            c.ok("추가 한 줄" in (m["value"] or ""), "앱을 다시 열어도 메모 글이 남아 있다",
                 repr((m["value"] or "")[-16:]))
            # 사진을 크게 보는 단추(🔍)를 누르면 크게 보기 — 그리고 닫으면 다시 조작된다
            # (v1.5.4 부터 사진 몸통은 글 수정이 먼저라, 사진 우상단 🔍 로만 연다)
            page.locator("#wdPage .wd-wm-zoom").first.click()
            page.wait_for_timeout(600)
            c.ok(page.evaluate("() => !document.querySelector('#lightbox').classList.contains('hidden')"),
                 "사진을 누르면 크게 보기(라이트박스)가 열린다")
            lb_img = page.evaluate("() => { const i = document.querySelector('#lbImg'); return i ? i.getAttribute('src') : ''; }")
            c.ok(bool(lb_img), "라이트박스에 그 메모 사진이 열린다")
            page.locator('#lightbox [data-close="lightbox"]').click()
            page.wait_for_timeout(400)
            c.ok(page.evaluate("() => document.querySelector('#lightbox').classList.contains('hidden')"),
                 "라이트박스를 닫으면 사진 위 막이 사라진다")
            c.ok(page.evaluate("() => !document.querySelector('#lightbox').offsetParent"),
                 "닫힌 라이트박스가 탭을 가로막지 않는다")
            page.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "memo_2photos_text.png"))

            # ============================================================
            print("\nD. 사진 배치 — 글 위로 끌어 옮기면 그 자리가 저장된다")
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(400)
            c.ok(page.evaluate("() => !!document.querySelector('#weekDiary.photo-mode')"),
                 "🖼️ 사진 배치를 켜면 종이가 photo-mode 가 된다")
            loc = page.locator("#wdPage .wd-wm .wd-ph").first
            loc.click()
            page.wait_for_timeout(250)
            c.ok(page.evaluate("() => !!document.querySelector('#wdPage .wd-wm .wd-ph.sel')"),
                 "사진을 누르면 선택 표시(테두리·손잡이)")
            before = page.evaluate(MEASURE)["photos"][0]
            bb = loc.bounding_box()
            dx, dy = -20, -90                      # 위(글자 위)로 끌어 올린다
            page.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
            page.mouse.down()
            page.mouse.move(bb["x"] + bb["width"] / 2 + dx, bb["y"] + bb["height"] / 2 + dy, steps=12)
            page.mouse.up()
            page.wait_for_timeout(700)
            after = page.evaluate(MEASURE)
            lay = saved_layout(page)
            c.ok(bool(lay) and lay.get("u") == "w",
                 "끌어 옮긴 사진의 자리(layout, 칸 폭 기준)가 그 주 기록에 저장된다",
                 json.dumps(lay, ensure_ascii=False))
            c.ok(after["photos"][0]["y"] < before["y"] - 0.05,
                 "사진이 글 위로 올라간다", "%.3f → %.3f" % (before["y"], after["photos"][0]["y"]))
            c.ok(after["out"] == 0, "글 위로 옮겨도 칸 밖으로 나가지 않는다", str(after["out"]))
            # 크기 버튼
            page.click("#wpbLarge")
            page.wait_for_timeout(700)
            scaled = saved_layout(page)
            c.ok(bool(scaled) and scaled.get("w", 0) > (lay or {}).get("w", 0) + 1,
                 "‘크게’ 버튼으로 사진을 키우면 저장된 폭도 커진다",
                 json.dumps({"before": (lay or {}).get("w"), "after": (scaled or {}).get("w")}))
            # 모서리 손잡이로 크기 조절
            handle = page.locator("#wdPage .wd-wm .wd-ph.sel .wd-ph-handle").first
            hb = handle.bounding_box()
            w0 = (saved_layout(page) or {}).get("w", 0)
            page.mouse.move(hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2)
            page.mouse.down()
            page.mouse.move(hb["x"] + hb["width"] / 2 + 26, hb["y"] + hb["height"] / 2 + 20, steps=10)
            page.mouse.up()
            page.wait_for_timeout(700)
            w1 = (saved_layout(page) or {}).get("w", 0)
            c.ok(w1 > w0 + 1, "모서리 손잡이로도 크기를 바꾸고 저장한다", "%.2f → %.2f" % (w0, w1))
            # 다시 열어도 같은 자리
            kept = page.evaluate(MEASURE)["photos"][0]
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)
            again = page.evaluate(MEASURE)["photos"][0]
            c.ok(all(abs(again[k] - kept[k]) <= 0.005 for k in ("x", "y", "w", "h")),
                 "앱을 다시 열어도 사진이 같은 자리·같은 크기",
                 json.dumps({"before": kept, "after": again}, ensure_ascii=False))
            # 초기화 → 자동 격자
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(350)
            page.locator("#wdPage .wd-wm .wd-ph").first.click()
            page.wait_for_timeout(250)
            page.click("#wpbReset")
            page.wait_for_timeout(900)
            rl = saved_layout(page)
            rm = page.evaluate(MEASURE)
            c.ok(rl is None and rm["overlaps"] == 0 and rm["out"] == 0,
                 "‘초기화’를 누르면 자동 격자로 돌아온다 (겹침·칸 밖 없음)",
                 json.dumps({"layout": rl, "overlaps": rm["overlaps"], "out": rm["out"]},
                            ensure_ascii=False))
            # 확대 135% 에서 끌기 — 1:1
            page.click("#wzIn")
            page.wait_for_timeout(500)
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(400)
            loc2 = page.locator("#wdPage .wd-wm .wd-ph").nth(1)
            loc2.click()
            page.wait_for_timeout(250)
            geom = page.evaluate("""() => {
              const c = document.querySelector('#wdPage .wd-wm');
              const layer = c.querySelector('.wd-phlayer');
              const el = c.querySelectorAll('.wd-ph')[1];
              const lb = layer.getBoundingClientRect(), b = el.getBoundingClientRect();
              return { layerW: lb.width, x: +el.dataset.lx, y: +el.dataset.ly,
                       cx: b.x + b.width / 2, cy: b.y + b.height / 2 };
            }""")
            gdx, gdy = -70, -35      # 왼쪽 위로 — 오른쪽 끝(폭 44% 는 x 56% 까지)에 걸리지 않게
            page.mouse.move(geom["cx"], geom["cy"])
            page.mouse.down()
            page.mouse.move(geom["cx"] + gdx, geom["cy"] + gdy, steps=10)
            page.mouse.up()
            page.wait_for_timeout(600)
            zl = saved_layout(page, "wm-1")
            exp_x = geom["x"] + gdx / geom["layerW"] * 100
            exp_y = geom["y"] + gdy / geom["layerW"] * 100
            c.ok(zl is not None and abs(zl["x"] - exp_x) <= 0.4 and abs(zl["y"] - exp_y) <= 0.4,
                 "135% 확대에서도 손가락 이동량과 사진 이동량이 1:1",
                 "기대 x%.2f y%.2f · 실제 %s" % (exp_x, exp_y, json.dumps(zl, ensure_ascii=False)))
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.wait_for_timeout(250)
            page.click("#wzOut")
            page.wait_for_timeout(400)

            # ============================================================
            print("\nE. 사진 8장 — 모두 보이고 겹치지 않는다 · 폰·PC·PDF 같은 자리")
            ctx8, page8, errs8 = load(768, 1024, 8)
            m8 = page8.evaluate(MEASURE)
            c.ok(m8["count"] == 8, "8장이 모두 그려진다 (+N 없음)", str(m8["count"]))
            c.ok(not m8["more"], "8장에도 ‘+N’ 가림 표시가 없다")
            c.ok(m8["overlaps"] == 0, "8장이 서로 겹치지 않는다", "겹친 쌍 %s" % m8["overlaps"])
            c.ok(m8["out"] == 0, "8장 모두 MEMO 칸 안에 있다", str(m8["out"]))
            page8.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "memo_8photos.png"))

            _, page1366, errs2 = load(1366, 1024, 8)
            m13 = page1366.evaluate(MEASURE)
            bad = []
            for i, (a, b) in enumerate(zip(m8["photos"], m13["photos"])):
                for k in ("x", "y", "w", "h"):
                    if abs(a[k] - b[k]) > 0.006:
                        bad.append("#%d %s %.4f≠%.4f" % (i, k, a[k], b[k]))
            c.ok(not bad, "아이패드 1366 과 768 에서 MEMO 사진 자리가 같은 비율", "; ".join(bad[:4]))
            c.ok(abs(m13["headerRatio"] - m8["headerRatio"]) < 0.001,
                 "머리줄:본문 높이 비율이 화면 크기마다 같다", "%s vs %s" % (
                     m8["headerRatio"], m13["headerRatio"]))

            # 주간 PDF
            page1366.evaluate("async () => { await NurungjiTest.buildWeekPrintHere(); }")
            page1366.wait_for_timeout(500)
            page1366.evaluate("() => document.body.classList.add('year-preview')")
            page1366.wait_for_timeout(800)
            pdf = page1366.evaluate(PDF_MEASURE)
            c.ok(bool(pdf and pdf.get("found")), "주간 PDF 에 MEMO 칸을 그렸다")
            if pdf and pdf.get("found"):
                c.ok(not pdf["hasArea"], "PDF MEMO 칸에도 사진 전용 영역(.yw-pharea)이 없다")
                c.ok(pdf["layerInBody"], "PDF 사진 레이어도 MEMO 칸 본문 전체에 깔린다")
                c.ok(abs(pdf["headerRatio"] - m8["headerRatio"]) < 0.002,
                     "화면과 PDF 의 머리줄:본문 높이 비율이 같다 (사진 좌표의 잣대)",
                     "화면 %s · PDF %s" % (m8["headerRatio"], pdf["headerRatio"]))
                c.ok(abs(pdf["pageW"] - 1069.6) <= 2, "PDF 종이 폭이 화면과 같다", str(pdf["pageW"]))
                c.ok(pdf["count"] == 8, "PDF MEMO 칸에 8장이 모두 찍힌다", str(pdf["count"]))
                c.ok("렌터카 반납" in (pdf["note"] or ""), "PDF MEMO 칸에 글이 벡터 텍스트로 찍힌다",
                     (pdf["note"] or "")[:30])
                bad2 = []
                for i, (s, pp) in enumerate(zip(m13["photos"], pdf["photos"])):
                    for k in ("x", "y", "w", "h"):
                        if abs(s[k] - pp[k]) > 0.006:
                            bad2.append("#%d %s %.4f≠%.4f" % (i, k, s[k], pp[k]))
                c.ok(not bad2, "PDF 사진이 화면과 같은 자리·비율", "; ".join(bad2[:4]))
                page1366.screenshot(path=str(SHOT / "memo_pdf_week.png"))
            page1366.evaluate("() => { NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")

            # 한 달 PDF (12월) — 같은 주간 장이 들어간다
            page1366.evaluate("async () => { await NurungjiTest.buildYearPrint(2026, {month: 12}); }")
            page1366.wait_for_timeout(800)
            page1366.evaluate("() => document.body.classList.add('year-preview')")
            page1366.wait_for_timeout(900)
            mpdf = page1366.evaluate(PDF_MEASURE)
            if mpdf and mpdf.get("found"):
                bad3 = []
                for i, (s, pp) in enumerate(zip(m13["photos"], mpdf["photos"])):
                    for k in ("x", "y", "w", "h"):
                        if abs(s[k] - pp[k]) > 0.006:
                            bad3.append("#%d %s" % (i, k))
                c.ok(not bad3, "한 달 PDF 의 MEMO 사진도 화면과 같은 자리", "; ".join(bad3[:4]))
                c.ok(abs(mpdf["headerRatio"] - m8["headerRatio"]) < 0.002,
                     "한 달 PDF 도 머리줄 높이 비율이 화면과 같다",
                     "화면 %s · PDF %s" % (m8["headerRatio"], mpdf["headerRatio"]))
            else:
                c.ok(False, "한 달 PDF 에 MEMO 칸을 그렸다", "칸을 찾지 못함")
            page1366.evaluate("() => { NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")

            # 폰 360
            ctx3, page3, errs3 = load(360, 780, 8)
            m3 = page3.evaluate(MEASURE)
            bad4 = []
            for i, (a, b) in enumerate(zip(m8["photos"], m3["photos"])):
                for k in ("x", "y", "w", "h"):
                    if abs(a[k] - b[k]) > 0.006:
                        bad4.append("#%d %s" % (i, k))
            c.ok(not bad4, "폰 360 과 아이패드 768 에서 MEMO 사진 자리가 같다", "; ".join(bad4[:4]))
            c.ok(m3["count"] == 8, "폰에서도 8장이 모두 보인다", str(m3["count"]))

            # ============================================================
            print("\nF. 지우기 — 라이트박스 🗑 로 메모 사진을 지운다")
            page3.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page3.wait_for_timeout(200)
            page3.locator("#wdPage .wd-wm-zoom").first.click()
            page3.wait_for_timeout(500)
            page3.locator("#lbDelete").click()
            page3.wait_for_timeout(1400)
            left = page3.evaluate("async () => (await NurungjiTest.weekMemoDebug('2026-11-29')).photos")
            gone = page3.evaluate("async () => await NurungjiTest.photoExists('wm-0')")
            c.ok(len(left) == 7, "지운 사진이 그 주 기록에서 빠진다", "%d장 남음" % len(left))
            c.ok(gone is False, "사진 파일도 함께 지워진다", str(gone))
            c.ok(page3.evaluate("() => document.querySelectorAll('#wdPage .wd-wm .wd-ph').length") == 7,
                 "화면에서도 7장으로 다시 그려진다")

            # ============================================================
            print("\nG. 백업·동기화 — 저장 좌표가 기록에 그대로 실린다")
            lay = page3.evaluate("""async () => {
              await NurungjiTest.setPhotoLayout('week:2026-11-29', 'wm-1', { x: 12.5, y: 8.5, w: 33.3 });
              const b = await NurungjiTest.buildBackup();
              const d = (b.days || []).find(x => x.date === '2026-11-29');
              const p = d && d.weekMemo && (d.weekMemo.photos || []).find(x => x.id === 'wm-1');
              return p ? (p.layout || null) : 'no-photo';
            }""")
            c.ok(bool(lay) and abs(lay.get("x", 0) - 12.5) < 0.01 and lay.get("u") == "w",
                 "백업(=동기화 파일과 같은 날 기록)에 사진 자리 좌표가 실린다",
                 json.dumps(lay, ensure_ascii=False))

            c.ok(not errs, "768 스크립트 오류 없음", "; ".join(errs[:3]))
            c.ok(not errs2, "1366 스크립트 오류 없음", "; ".join(errs2[:3]))
            c.ok(not errs3, "폰 360 스크립트 오류 없음", "; ".join(errs3[:3]))
            c.ok(not errs8, "8장 화면 스크립트 오류 없음", "; ".join(errs8[:3]))
            for x in (ctx, ctx8, ctx3):
                x.close()
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0 if c.summary() else 1


if __name__ == "__main__":
    sys.exit(main())
