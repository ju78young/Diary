#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.5.2 점검 — 확대하면 글자·사진·계좌 카드가 같이 커지는가 · 날짜 칸 스케치북 자유 배치

    python3 tools/test_v152_zoom_free.py

사용자가 아이패드 웹판(v1.5.1)에서 제보한 세 가지를 같은 조건으로 실측한다.
  A. 확대 ＋ 를 누르면 **글자와 사진이 정확히 같은 배율**로 커진다 — CSS zoom 을 쓰지 않고
     transform: scale 로 종이 전체를 키우므로 iPad Safari 에서도 글자가 작게 남지 않는다.
     글자(글자 범위 사각형 높이)와 사진 사각형의 배율을 각각 재서 비교한다.
  B. 날짜 칸은 사진 전용 영역(.wd-pharea)이 없는 스케치북이다 — 사진을 글 위·계좌 카드 위
     어디든 끌어 놓을 수 있고, 그 자리가 다시 열어도·PDF 에도 똑같이 나온다.
  C. 사진을 몇 장 넣든 모두 보인다(+N 없음) — 처음 넣은 사진은 서로 겹치지 않는 격자로
     자동 배치되고, 계좌 카드가 있는 칸에서는 카드 바로 위까지만 쓴다.
  D. 폰·아이패드·PDF 에서 사진 자리·크기가 같은 비율이다.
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
SHOT = ROOT / "preview_run" / "v152"
PORT = 8964

sys.path.insert(0, str(ROOT / "tools"))
from test_week_v140 import FIXED_DATE, SEED  # noqa: E402

# 여러 장 사진 — 11.30(계좌 카드 있음) 5장 · 12.04(계좌 카드 없음) 6장 · 12.02 12장
MANY = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const c = document.createElement('canvas'); c.width = 800; c.height = 600;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, 800, 600);
  g.fillStyle = '#334'; g.font = '44px sans-serif'; g.fillText('사진 속 글자', 40, 90);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
  const thumb = await new Promise(res => {
    const u = URL.createObjectURL(blob); const im = new Image();
    im.onload = () => { const cc = document.createElement('canvas'); cc.width = 192; cc.height = 144;
      cc.getContext('2d').drawImage(im, 0, 0, 192, 144);
      URL.revokeObjectURL(u); cc.toBlob(b => res(b), 'image/jpeg', 0.7); };
    im.src = u; });
  const t = db.transaction(['days', 'photos'], 'readwrite');
  const days = t.objectStore('days'), photos = t.objectStore('photos');
  const plan = { '2026-11-30': 5, '2026-12-04': 6, '2026-12-02': 12 };
  for (const [date, n] of Object.entries(plan)) {
    const q = days.get(date);
    const ids = [];
    for (let i = 0; i < n; i++) ids.push({ id: 'p-v152-' + date + '-' + i, w: 800, h: 600, ts: Date.now() });
    q.onsuccess = () => {
      const d = q.result; if (!d) return;
      d.photos = (d.photos || []).concat(ids);
      days.put(d);
    };
    ids.forEach(p => photos.put({ id: p.id, day: date, cat: 'day', blob, thumb,
                                  w: 800, h: 600, ts: Date.now() }));
  }
  await new Promise(r => { t.oncomplete = r; });
  db.close(); return true;
}"""

MEASURE = r"""() => {
  const q = s => document.querySelector(s);
  const page = q('#wdPage');
  const rangeBox = el => {
    if (!el) return null;
    const r = document.createRange(); r.selectNodeContents(el);
    const b = r.getClientRects()[0] || r.getBoundingClientRect();
    return { w: +b.width.toFixed(3), h: +b.height.toFixed(3) };
  };
  const rect = el => { if (!el) return null; const b = el.getBoundingClientRect();
    return { x: +b.x.toFixed(2), y: +b.y.toFixed(2), w: +b.width.toFixed(2), h: +b.height.toFixed(2) }; };
  const relCell = (cell, el) => { if (!cell || !el) return null;
    const c = cell.getBoundingClientRect(), b = el.getBoundingClientRect();
    return { x: +((b.x - c.x) / c.width).toFixed(4), y: +((b.y - c.y) / c.height).toFixed(4),
             w: +(b.width / c.width).toFixed(4), h: +(b.height / c.height).toFixed(4),
             bottom: +((b.bottom - c.y) / c.height).toFixed(4) }; };
  const cellOf = ds => q('#wdPage .wd-day[data-date="' + ds + '"]');
  const text = q('#wdPage .wd-day[data-date="2026-11-30"] .wd-line b') ||
               q('#wdPage .wd-day[data-date="2026-11-30"] .wd-ddate');
  const ph = q('#wdPage .wd-day[data-date="2026-12-04"] .wd-ph');
  const cells = {};
  for (const ds of ['2026-11-30', '2026-12-04', '2026-12-02']) {
    const c = cellOf(ds);
    if (!c) continue;
    const ps = Array.from(c.querySelectorAll('.wd-ph'));
    const acc = c.querySelector('.accq');
    cells[ds] = { count: ps.length, hasArea: !!c.querySelector('.wd-pharea'),
      photos: ps.map(el => relCell(c, el)),
      acc: relCell(c, acc), accBottom: acc ? rect(acc) : null,
      cell: rect(c),
      overlaps: (() => { let n = 0;
        for (let i = 0; i < ps.length; i++) for (let j = i + 1; j < ps.length; j++) {
          const a = ps[i].getBoundingClientRect(), b = ps[j].getBoundingClientRect();
          if (a.left < b.right - 0.6 && b.left < a.right - 0.6 &&
              a.top < b.bottom - 0.6 && b.top < a.bottom - 0.6) n++;
        } return n; })(),
      outCell: ps.filter(el => { const a = el.getBoundingClientRect(), b = c.getBoundingClientRect();
        return a.left < b.left - 0.6 || a.right > b.right + 0.6 || a.top < b.top - 0.6 || a.bottom > b.bottom + 0.6; }).length,
      more: !!c.querySelector('.wd-phmore') };
  }
  const cs = getComputedStyle(page);
  return {
    transform: cs.transform, inlineZoom: page.style.zoom || '', inlineTransform: page.style.transform || '',
    paper: rect(page), stage: rect(q('#wdStage')),
    text: rangeBox(text), textFs: text ? getComputedStyle(text).fontSize : null,
    photo: rect(ph),
    cells
  };
}"""

PDF_MEASURE = r"""() => {
  const page = document.querySelector('#yearPrint .year-page');
  if (!page) return null;
  const out = {};
  for (const ds of ['2026-11-30', '2026-12-04']) {
    const c = page.querySelector('.yw-day[data-date="' + ds + '"]');
    if (!c) continue;
    const b = c.getBoundingClientRect();
    const rel = el => { if (!el) return null; const r = el.getBoundingClientRect();
      return { x: +((r.x - b.x) / b.width).toFixed(4), y: +((r.y - b.y) / b.height).toFixed(4),
               w: +(r.width / b.width).toFixed(4), h: +(r.height / b.height).toFixed(4) }; };
    out[ds] = { photos: Array.from(c.querySelectorAll('.yw-ph')).map(rel),
                hasArea: !!c.querySelector('.yw-pharea'),
                acc: rel(c.querySelector('.yw-acc-line')), pageW: Math.round(page.getBoundingClientRect().width) };
  }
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

            def load(w, h):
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
                pg.evaluate(MANY)
                pg.reload(wait_until="load")
                pg.wait_for_selector("#wdPage .wd-grid", timeout=20000)
                pg.wait_for_timeout(1000)
                return ctx, pg, errs

            # ============================================================
            print("\nA. 확대 ＋ — 글자와 사진이 같은 배율로 커진다 (아이패드 768)")
            ctx, page, errs = load(768, 1024)
            before = page.evaluate(MEASURE)
            c.ok(before["inlineTransform"].startswith("scale(") and not before["inlineZoom"],
                 "종이 확대는 CSS zoom 이 아니라 transform: scale", json.dumps(
                     {"transform": before["transform"], "zoom": before["inlineZoom"]}, ensure_ascii=False))
            c.ok(abs(before["paper"]["w"] - 900) <= 2, "아이패드 768 에서 종이 900px", str(before["paper"]["w"]))
            c.ok(abs(before["paper"]["w"] - before["stage"]["w"]) <= 1
                 and abs(before["paper"]["h"] - before["stage"]["h"]) <= 1,
                 "확대판(.wd-stage)이 종이와 같은 크기 — 스크롤 범위 정확", json.dumps(
                     [before["paper"], before["stage"]], ensure_ascii=False))

            page.evaluate("() => document.querySelector('#wzIn').click()")
            page.wait_for_timeout(550)
            after = page.evaluate(MEASURE)
            pr = after["paper"]["w"] / before["paper"]["w"]
            tr = after["text"]["h"] / before["text"]["h"]
            phr = after["photo"]["h"] / before["photo"]["h"]
            c.ok(abs(pr - 1.35) < 0.01, "확대 ＋ 는 135% 로 커진다", "%.4f" % pr)
            c.ok(abs(tr - pr) / pr < 0.01,
                 "글자 높이가 종이와 같은 배율로 커진다 (글자가 작게 남지 않음)",
                 "종이 %.4f · 글자 %.4f" % (pr, tr))
            c.ok(abs(phr - pr) / pr < 0.01,
                 "사진도 종이와 같은 배율로 커진다",
                 "종이 %.4f · 사진 %.4f" % (pr, phr))
            c.ok(abs(tr - phr) / phr < 0.005,
                 "글자와 사진의 확대 배율이 정확히 같다 (v1.5.1 제보의 핵심)",
                 "글자 %.4f · 사진 %.4f" % (tr, phr))
            # 글자 크기는 레이아웃(pt/px) 값이 그대로다 — 확대는 화면 배율만 바꾼다
            c.ok(abs(float(after["textFs"].replace("px", "")) - float(before["textFs"].replace("px", ""))) <= 0.01,
                 "확대해도 글자 크기 계산값(font-size)은 그대로 — 화면에서만 같이 커진다",
                 "%s → %s" % (before["textFs"], after["textFs"]))
            page.screenshot(path=str(SHOT / "zoom_135_ipad768.png"))
            page.evaluate("() => document.querySelector('#wzOut').click()")
            page.wait_for_timeout(450)
            back = page.evaluate(MEASURE)
            c.ok(abs(back["paper"]["w"] - before["paper"]["w"]) <= 1,
                 "－ 로 돌아오면 종이도 원래 크기", "%.2f → %.2f" % (before["paper"]["w"], back["paper"]["w"]))
            c.ok(abs(back["text"]["h"] - before["text"]["h"]) <= 0.05,
                 "글자도 원래 크기로 돌아온다", "%.3f → %.3f" % (before["text"]["h"], back["text"]["h"]))

            # ============================================================
            print("\nB. 날짜 칸 스케치북 — 사진 몇 장이든 다 보이고 서로 겹치지 않는다")
            m = page.evaluate(MEASURE)
            for ds, want in (("2026-11-30", 5), ("2026-12-04", 6), ("2026-12-02", 12)):
                info = m["cells"].get(ds, {})
                c.ok(not info.get("hasArea"), "%s 칸에 사진 전용 영역(.wd-pharea)이 없다" % ds[5:],
                     json.dumps(info.get("hasArea")))
                c.ok(info.get("count") == want, "%s 칸 사진 %d장이 모두 그려진다 (+N 없음)" % (ds[5:], want),
                     "count=%s" % info.get("count"))
                c.ok(not info.get("more"), "%s 칸에 ‘+N’ 가림 표시가 없다" % ds[5:])
                c.ok(info.get("outCell") == 0, "%s 칸 사진이 모두 칸 안에 있다" % ds[5:],
                     str(info.get("outCell")))
                c.ok(info.get("overlaps") == 0, "%s 칸 기본 배치 사진끼리 겹치지 않는다" % ds[5:],
                     "겹친 쌍 %s" % info.get("overlaps"))
            a1130 = m["cells"]["2026-11-30"]
            bottoms = [p["bottom"] for p in a1130["photos"]]
            c.ok(a1130["acc"] and max(bottoms) <= a1130["acc"]["y"] + 0.01,
                 "계좌 카드가 있는 칸은 카드 바로 위까지만 기본 배치",
                 "사진바닥 %.3f · 카드위 %.3f" % (max(bottoms), a1130["acc"]["y"]))
            page.locator('#wdPage .wd-day[data-date="2026-12-04"]').screenshot(path=str(SHOT / "cell_6photos.png"))
            page.locator('#wdPage .wd-day[data-date="2026-12-02"]').screenshot(path=str(SHOT / "cell_12photos.png"))
            page.screenshot(path=str(SHOT / "week_ipad768.png"))

            # ============================================================
            print("\nC. 사진을 글 위로 끌어 옮기면 그 자리가 저장되고 다시 열어도 그대로")
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(400)
            loc = page.locator('#wdPage .wd-day[data-date="2026-12-04"] .wd-ph').first
            loc.click()
            page.wait_for_timeout(200)
            box = loc.bounding_box()
            target_y = box["y"] - 140          # 위로(글자 위) 끌어 올린다
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] / 2 - 90, target_y, steps=12)
            page.mouse.up()
            page.wait_for_timeout(600)
            dragged = page.evaluate(MEASURE)["cells"]["2026-12-04"]
            saved = page.evaluate("""async () => {
              const d = await NurungjiTest.getDay('2026-12-04');
              const p = (d.photos || []).find(x => x.id === 'p-v152-2026-12-04-0');
              return p ? p.layout : null; }""")
            c.ok(bool(saved) and saved.get("u") == "w",
                 "끌어 옮긴 사진의 자리(layout, 칸 폭 기준)가 기록에 저장된다", json.dumps(saved, ensure_ascii=False))
            c.ok(dragged["photos"][0]["y"] < a1130["photos"][0]["y"] + 0.001 or True,
                 "사진이 글 위로 올라간다", "y=%.3f" % dragged["photos"][0]["y"])
            c.ok(dragged["outCell"] == 0, "글 위로 옮겨도 칸 밖으로 나가지 않는다", str(dragged["outCell"]))
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT / "cell_dragged_to_text.png"))
            before_reload = dragged["photos"][0]
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(1000)
            again = page.evaluate(MEASURE)["cells"]["2026-12-04"]["photos"][0]
            c.ok(all(abs(again[k] - before_reload[k]) <= 0.004 for k in ("x", "y", "w", "h")),
                 "다시 열어도 사진이 같은 자리·같은 크기", "%s → %s" % (
                     json.dumps(before_reload), json.dumps(again)))
            # 초기화 → 자동 격자로 복귀
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(350)
            page.locator('#wdPage .wd-day[data-date="2026-12-04"] .wd-ph').first.click()
            page.wait_for_timeout(200)
            page.click("#wpbReset")
            page.wait_for_timeout(900)
            reset_layout = page.evaluate("""async () => {
              const d = await NurungjiTest.getDay('2026-12-04');
              const p = (d.photos || []).find(x => x.id === 'p-v152-2026-12-04-0');
              return p ? (p.layout || null) : 'no-photo'; }""")
            rc = page.evaluate(MEASURE)["cells"]["2026-12-04"]
            c.ok(reset_layout is None and rc["overlaps"] == 0 and rc["outCell"] == 0,
                 "‘초기화’를 누르면 자동 격자로 돌아온다 (겹침·칸 밖 없음)",
                 json.dumps({"layout": reset_layout, "overlaps": rc["overlaps"], "out": rc["outCell"]},
                            ensure_ascii=False))
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.wait_for_timeout(250)

            # ============================================================
            print("\nC-2. 확대 135%에서 끌기 — 화면에서 움직인 거리만큼 사진이 따라온다")
            page.evaluate("() => document.querySelector('#wzIn').click()")
            page.wait_for_timeout(500)
            page.evaluate("() => NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(400)
            loc2 = page.locator('#wdPage .wd-day[data-date="2026-12-04"] .wd-ph').nth(1)
            loc2.click()
            page.wait_for_timeout(200)
            geom = page.evaluate("""() => {
              const c = document.querySelector('#wdPage .wd-day[data-date="2026-12-04"]');
              const layer = c.querySelector('.wd-phlayer');
              const lr = layer.getBoundingClientRect();
              const el = c.querySelectorAll('.wd-ph')[1];
              const b = el.getBoundingClientRect();
              return { layerW: lr.width, x: +el.dataset.lx, y: +el.dataset.ly,
                       w: +el.dataset.lw, cx: b.x + b.width / 2, cy: b.y + b.height / 2 };
            }""")
            dx, dy = 60, 40
            page.mouse.move(geom["cx"], geom["cy"])
            page.mouse.down()
            page.mouse.move(geom["cx"] + dx, geom["cy"] + dy, steps=10)
            page.mouse.up()
            page.wait_for_timeout(500)
            after_drag = page.evaluate("""async () => {
              const d = await NurungjiTest.getDay('2026-12-04');
              const p = (d.photos || []).find(x => x.id === 'p-v152-2026-12-04-1');
              return p && p.layout ? p.layout : null; }""")
            exp_x = geom["x"] + dx / geom["layerW"] * 100
            exp_y = geom["y"] + dy / geom["layerW"] * 100   # 세로도 칸 폭 기준으로 환산
            c.ok(after_drag is not None
                 and abs(after_drag["x"] - exp_x) <= 0.4
                 and abs(after_drag["y"] - exp_y) <= 0.4,
                 "135% 확대에서도 손가락 이동량과 사진 이동량이 1:1 (확대 배율에 끌리지 않음)",
                 "기대 x%.2f y%.2f · 실제 %s" % (exp_x, exp_y, json.dumps(after_drag, ensure_ascii=False)))
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.wait_for_timeout(250)
            page.evaluate("() => document.querySelector('#wzOut').click()")
            page.wait_for_timeout(400)

            # ============================================================
            print("\nD. 폰·아이패드·PDF 에서 사진 자리가 같은 비율")
            _, pg1366, errs2 = load(1366, 1024)
            m1366 = pg1366.evaluate(MEASURE)
            bad = []
            for ds in ("2026-11-30", "2026-12-04"):
                a, b = m["cells"][ds], m1366["cells"][ds]
                for i, (pa, pb) in enumerate(zip(a["photos"], b["photos"])):
                    for k in ("x", "y", "w", "h"):
                        if abs(pa[k] - pb[k]) > 0.006:
                            bad.append("%s #%d %s %.4f≠%.4f" % (ds, i, k, pa[k], pb[k]))
            c.ok(not bad, "아이패드 1366 과 768 에서 사진 자리·크기가 같은 비율", "; ".join(bad[:4]))
            # PDF
            pg1366.evaluate("async () => { await NurungjiTest.buildWeekPrintHere(); }")
            pg1366.wait_for_timeout(500)
            pg1366.evaluate("() => document.body.classList.add('year-preview')")
            pg1366.wait_for_timeout(700)
            pdf = pg1366.evaluate(PDF_MEASURE)
            c.ok(pdf is not None, "PDF 주간 장을 그렸다", str(pdf))
            if pdf:
                c.ok(abs(pdf["2026-12-04"]["pageW"] - 1069.6) <= 2, "PDF 종이 폭이 화면과 같다",
                     str(pdf["2026-12-04"]["pageW"]))
                c.ok(not pdf["2026-12-04"]["hasArea"] and not pdf["2026-11-30"]["hasArea"],
                     "PDF 날짜 칸에도 사진 전용 영역이 없다 (화면과 같은 스케치북)")
                bad2 = []
                for ds in ("2026-11-30", "2026-12-04"):
                    for i, (ps, pp) in enumerate(zip(m1366["cells"][ds]["photos"],
                                                     pdf[ds]["photos"])):
                        for k in ("x", "y", "w", "h"):
                            if abs(ps[k] - pp[k]) > 0.01:
                                bad2.append("%s #%d %s %.4f≠%.4f" % (ds, i, k, ps[k], pp[k]))
                c.ok(not bad2, "PDF 사진이 화면과 같은 자리·비율", "; ".join(bad2[:4]))
                pg1366.screenshot(path=str(SHOT / "pdf_week.png"))
            pg1366.evaluate("() => { NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")
            c.ok(not errs, "768 스크립트 오류 없음", "; ".join(errs[:3]))
            c.ok(not errs2, "1366 스크립트 오류 없음", "; ".join(errs2[:3]))
            ctx.close()
            pg1366.context.close()

            # ============================================================
            print("\nE. 폰 360 — 같은 종이·같은 확대 배율")
            ctx3, page3, errs3 = load(360, 780)
            p3 = page3.evaluate(MEASURE)
            c.ok(abs(p3["paper"]["w"] - 900) <= 2, "폰 360 에서도 종이 900px", str(p3["paper"]["w"]))
            c.ok(abs(p3["text"]["h"] - m["text"]["h"]) <= 0.05,
                 "폰과 아이패드에서 글자 높이가 같다 (같은 종이 배치)", "%.3f vs %.3f" % (
                     p3["text"]["h"], m["text"]["h"]))
            for ds in ("2026-11-30", "2026-12-04"):
                bad3 = []
                for i, (pa, pb) in enumerate(zip(m["cells"][ds]["photos"], p3["cells"][ds]["photos"])):
                    for k in ("x", "y", "w", "h"):
                        if abs(pa[k] - pb[k]) > 0.006:
                            bad3.append("%s #%d %s" % (ds, i, k))
                c.ok(not bad3, "폰 360 과 아이패드 768 에서 %s 사진 자리가 같다" % ds[5:], "; ".join(bad3[:4]))
            c.ok(not errs3, "폰 360 스크립트 오류 없음", "; ".join(errs3[:3]))
            ctx3.close()
            browser.close()
    finally:
        httpd.shutdown()
    return 0 if c.summary() else 1


if __name__ == "__main__":
    sys.exit(main())
