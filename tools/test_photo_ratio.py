#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📷 사진 가로세로 비율 고정 점검 (Playwright · v1.3.2)

    python3 tools/test_photo_ratio.py             # 점검 + 스크린샷
    python3 tools/test_photo_ratio.py --shots-only

사용자 제보: "다이어리 사진관련 가로세로가 틀린데" — 세로 화면에서 잡은 사진이
가로 화면으로 돌리면 세로로 길게 늘어났다. v1.3.2 는 사진 자리를 모두 ‘칸 폭’
기준으로 바꿔 회전·확대·PDF 어디서나 원본 비율을 지키게 했다.

확인하는 것
  1. 자유 배치 사진 — 세로/가로 화면에서 상자 비율 = 사진 원본 비율 (naturalWidth/Height)
  2. 회전해도 사진의 자리·크기가 ‘칸 폭’ 기준으로 그대로 (글자 위로 튀지 않음)
  3. 픽셀 검증 — 화면에 그려진 사진 원본의 가로·세로 눈금 위치가 늘어나지 않았는지
  4. 예전(v1.3.1) 저장값 · 기본 배치(아래 나란히) · 칸 아래 끝에 붙인 사진 · 확대 상태
  5. 한 달 PDF(가로 A4)의 날짜 칸 사진도 같은 비율
  6. 주간 칸 머리줄에 기온이 없고, 일간 화면에는 남아 있는지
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

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
# 날짜가 흐르면 ‘이번 주’가 2026-11-30 이 있던 주에서 멀어진다 — 점검 날짜를 고정한다
from test_week_v140 import FIXED_DATE  # noqa: E402
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run"
PORT = 8894

# 점검용 사진 — 가로·세로 눈금이 또렷한 표(900 × 1200). 눈금 위치를 픽셀로 잰다.
PHOTO_W, PHOTO_H = 900, 1200
ROW_FRACS = [0.12 + i * 0.08 for i in range(10)]      # 가로줄 10개
COL_FRACS = [0.16, 0.50, 0.84]                        # 세로줄 3개

SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const c = document.createElement('canvas'); c.width = opt.w; c.height = opt.h;
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, opt.w, opt.h);
  g.fillStyle = '#123a6b'; g.fillRect(0, 0, opt.w, opt.h * 0.06);
  g.strokeStyle = '#111'; g.lineWidth = Math.max(5, opt.w * 0.012);
  opt.rows.forEach(f => { g.beginPath(); g.moveTo(0, opt.h * f); g.lineTo(opt.w, opt.h * f); g.stroke(); });
  g.strokeStyle = '#8a1010'; g.lineWidth = Math.max(5, opt.w * 0.012);
  opt.cols.forEach(f => { g.beginPath(); g.moveTo(opt.w * f, 0); g.lineTo(opt.w * f, opt.h); g.stroke(); });
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.92));
  const tc = document.createElement('canvas'); tc.width = 180; tc.height = 240;
  tc.getContext('2d').drawImage(c, 0, 0, 180, 240);
  const tBlob = await new Promise(r => tc.toBlob(r, 'image/jpeg', 0.7));
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const sched = [
    { id: 'a1', time: '15:40', title: '제주항공 7C509 (김해-제주)', done: false },
    { id: 'a2', time: '17:00', title: '퍼시픽렌트카 픽업 (셀토스 2026)', done: false },
    { id: 'a3', time: '18:30', title: '에어비앤비 체크인', done: false },
    { id: 'a4', time: '19:15', title: '1일차 저녁: 고등어횟집', done: false },
    { id: 'a5', time: '', title: '점심 추어탕', done: false },
    { id: 'a6', time: '', title: 'AI활용경진대회 결과보고서 제출완료', done: false },
    { id: 'a7', time: '', title: '본선진출자에게 AI 구독비 지원방법 공유', done: false }];
  const rows = [
    mk(opt.date, { weather: 'sunny', temp: '최저 4° / 최고 16°', shift: 'vacation', mood: 'smile',
      schedules: sched,
      photos: [{ id: 'pdemo', w: opt.w, h: opt.h, ts: Date.now(), layout: opt.layout }],
      account: { amount: '7000', profit: '', pension: '', isa: '', note: '', photos: [], index: null } }),
    mk('2026-11-29', { memo: '제주 여행 전날 밤 짐 싸기.' }),
    mk('2026-12-01', { memo: '제주 둘째 날' })
  ];
  await new Promise(r => { const t = db.transaction(['days','photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    t.objectStore('photos').put({ id: 'pdemo', day: opt.date, cat: 'day', blob, thumb: tBlob,
      w: opt.w, h: opt.h, ts: Date.now() });
    t.oncomplete = r; });
  db.close(); return true;
}"""

MEASURE = r"""() => {
  const page = document.querySelector('#wdPage');
  const out = { zoom: page ? (page.style.zoom || '1') : '', items: [], heads: [], temps: 0 };
  document.querySelectorAll('#wdPage .wd-day').forEach(cell => {
    const head = cell.querySelector('.wd-dhead');
    if (head) out.heads.push(head.innerText.replace(/\s+/g, ' ').trim());
    if (cell.querySelector('.wd-temp')) out.temps++;
  });
  document.querySelectorAll('#wdPage .wd-ph').forEach(ph => {
    const layer = ph.closest('.wd-phlayer');
    const img = ph.querySelector('img');
    const lb = layer.getBoundingClientRect();
    const b = ph.getBoundingClientRect();
    out.items.push({
      date: ph.dataset.date, free: ph.classList.contains('ph-free'),
      layer: { w: +lb.width.toFixed(2), h: +lb.height.toFixed(2) },
      // 자리·크기를 모두 ‘칸 폭’ 기준으로 (세로 화면/가로 화면 비교용)
      xw: +((b.left - lb.left) / lb.width * 100).toFixed(2),
      yw: +((b.top - lb.top) / lb.width * 100).toFixed(2),
      ww: +(b.width / lb.width * 100).toFixed(2),
      hw: +(b.height / lb.width * 100).toFixed(2),
      ar: +(b.width / b.height).toFixed(4),
      bottom: +((b.top + b.height - lb.top) / lb.height * 100).toFixed(2),
      fit: img ? getComputedStyle(img).objectFit : '',
      nat: img ? +(img.naturalWidth / img.naturalHeight).toFixed(4) : 0
    });
  });
  return out;
}"""

MEASURE_PDF = r"""() => {
  const out = [];
  document.querySelectorAll('#yearPrint .yw-ph').forEach(ph => {
    const layer = ph.closest('.yw-phlayer');
    const img = ph.querySelector('img');
    const lb = layer.getBoundingClientRect();
    const b = ph.getBoundingClientRect();
    out.push({ free: ph.classList.contains('ph-free'), ar: +(b.width / b.height).toFixed(4),
      nat: img ? +(img.naturalWidth / img.naturalHeight).toFixed(4) : 0,
      fit: img ? getComputedStyle(img).objectFit : '',
      xw: +((b.left - lb.left) / lb.width * 100).toFixed(2),
      yw: +((b.top - lb.top) / lb.width * 100).toFixed(2),
      ww: +(b.width / lb.width * 100).toFixed(2),
      bottom: +((b.top + b.height - lb.top) / lb.height * 100).toFixed(2) });
  });
  // PDF 머리줄에 기온이 남아 있는지
  const tempHeads = Array.from(document.querySelectorAll('#yearPrint .yw-dhead'))
    .filter(h => /최저|최고/.test(h.innerText)).length;
  const dayTemps = document.querySelectorAll('#tempInput').length;
  return { photos: out, tempHeads, hasTempInput: dayTemps };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def marker_fractions(png):
    """스크린샷 안에서 가로줄·세로줄의 위치를 비율로 잰다 (사진이 늘어났는지 픽셀로 확인)."""
    im = Image.open(png).convert("L")
    w, h = im.size
    px = im.load()
    # 테두리(1px 선 + 둥근 모서리)를 피해 안쪽만 본다
    m = max(3, int(min(w, h) * 0.02))
    rows = []
    for y in range(m, h - m):
        dark = sum(1 for x in range(m, w - m) if px[x, y] < 110)
        rows.append((y, dark / max(1, (w - 2 * m))))
    cols = []
    for x in range(m, w - m):
        dark = sum(1 for y in range(m, h - m) if px[x, y] < 110)
        cols.append((x, dark / max(1, (h - 2 * m))))
    def peaks(prof, lo=0.5):
        out, run = [], []
        for i, v in prof:
            if v >= lo:
                run.append(i)
            elif run:
                out.append(sum(run) / len(run)); run = []
        if run:
            out.append(sum(run) / len(run))
        return out
    # 머리 띠(진한 남색)도 하나의 ‘줄’로 잡히므로 첫 번째는 버린다
    r = peaks(rows)[1:]
    c = peaks(cols)
    return {
        "rows": [round(y / h, 3) for y in r],
        "cols": [round(x / w, 3) for x in c],
        "size": [w, h],
    }


def join_shots(a, b, out, pad=14, bg=(255, 253, 249)):
    ia, ib = Image.open(a), Image.open(b)
    h = max(ia.height, ib.height)
    canvas = Image.new("RGB", (ia.width + ib.width + pad * 3, h + pad * 2), bg)
    canvas.paste(ia, (pad, pad + (h - ia.height) // 2))
    canvas.paste(ib, (pad * 2 + ia.width, pad + (h - ib.height) // 2))
    canvas.save(out)


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    fails, checks = [], []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)
        print(("  ✅ " if cond else "  ❌ ") + name + (("  — " + detail) if detail else ""))

    def close(a, b, tol):
        return abs(a - b) <= tol

    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.add_init_script(FIXED_DATE)
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)

            def seed(layout, date="2026-11-30"):
                page.evaluate(SEED, {"w": PHOTO_W, "h": PHOTO_H, "rows": ROW_FRACS,
                                     "cols": COL_FRACS, "layout": layout, "date": date})
                page.reload(wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
                page.evaluate("""() => { const b=document.querySelector('.tab[data-view="week"]'); if(b) b.click(); }""")
                page.wait_for_timeout(700)

            def set_week(date="2026-11-30"):
                page.evaluate("""(d) => { const w = window.NurungjiTest; return w ? null : null; }""", date)

            def to_portrait():
                page.set_viewport_size({"width": 412, "height": 915})
                page.wait_for_timeout(900)

            def to_landscape():
                page.set_viewport_size({"width": 915, "height": 412})
                page.wait_for_timeout(900)

            def item():
                m = page.evaluate(MEASURE)
                it = [x for x in m["items"] if x["date"] == "2026-11-30"]
                return (it[0] if it else None), m

            def cell(date="2026-11-30"):
                el = page.query_selector(f'#wdPage .wd-day[data-date="{date}"]')
                return el

            # ── 1. 자유 배치 (새 좌표계: 모두 칸 폭 기준) ─────────────────────
            print("\n[1] 자유 배치 사진 — 세로 / 가로")
            seed({"x": 56, "y": 17.4, "w": 36, "h": 48, "u": "w"})
            to_portrait()
            a, m = item()
            if not a:
                print("  ❌ 사진을 찾지 못했습니다"); return 1
            ok("세로 — 상자 비율 = 원본 비율", close(a["ar"], a["nat"], 0.01), f'{a["ar"]} vs {a["nat"]}')
            cell().screenshot(path=str(SHOT / "v132_portrait_cell.png"))
            page.screenshot(path=str(SHOT / "v132_portrait.png"))
            px_a = marker_fractions(SHOT / "v132_portrait_cell.png")
            shot_a = page.query_selector('#wdPage .wd-ph.ph-free')
            shot_a.screenshot(path=str(SHOT / "v132_portrait_photo.png"))
            ma = marker_fractions(SHOT / "v132_portrait_photo.png")

            page.set_viewport_size({"width": 915, "height": 412})
            page.wait_for_timeout(1000)
            b, m2 = item()
            ok("가로 — 상자 비율 = 원본 비율", close(b["ar"], b["nat"], 0.01), f'{b["ar"]} vs {b["nat"]}')
            ok("가로 — 세로 화면과 같은 비율 (찌그러짐 없음)", close(a["ar"], b["ar"], 0.01),
               f'{a["ar"]} → {b["ar"]}')
            ok("가로 — 자리·크기가 ‘칸 폭’ 기준으로 그대로",
               close(a["xw"], b["xw"], 1.2) and close(a["yw"], b["yw"], 1.2) and close(a["ww"], b["ww"], 1.2),
               f'x {a["xw"]}→{b["xw"]} · y {a["yw"]}→{b["yw"]} · w {a["ww"]}→{b["ww"]}')
            ok("가로 — 칸 안에 들어감 (글자·계좌 줄과 겹치지 않음)", b["bottom"] <= 100.5, f'아래 {b["bottom"]}%')
            page.screenshot(path=str(SHOT / "v132_landscape.png"))
            shot_b = page.query_selector('#wdPage .wd-ph.ph-free')
            shot_b.screenshot(path=str(SHOT / "v132_landscape_photo.png"))
            mb = marker_fractions(SHOT / "v132_landscape_photo.png")
            ok("픽셀 — 세로 화면 사진의 가로줄 간격이 원본과 같음",
               all(close(x, y, 0.03) for x, y in zip(ma["rows"], ROW_FRACS)), f'{ma["rows"]}')
            ok("픽셀 — 가로 화면 사진의 가로줄 간격이 원본과 같음",
               all(close(x, y, 0.03) for x, y in zip(mb["rows"], ROW_FRACS)), f'{mb["rows"]}')
            ok("픽셀 — 세로줄 위치도 원본과 같음",
               all(close(x, y, 0.03) for x, y in zip(ma["cols"], COL_FRACS)) and
               all(close(x, y, 0.03) for x, y in zip(mb["cols"], COL_FRACS)),
               f'{ma["cols"]} / {mb["cols"]}')
            ok("머리줄 — 주간 칸에 기온 표시 없음", m2["temps"] == 0, f'기온 badge {m2["temps"]}개')
            ok("머리줄 — 날씨 아이콘은 그대로", any("☀" in h for h in m2["heads"]),
               " / ".join(h for h in m2["heads"] if "11.30" in h))

            # ── 2. 확대(＋) 상태 ────────────────────────────────────────────
            print("\n[2] 가로 화면에서 확대 135%")
            page.click("#wzIn")
            page.wait_for_timeout(700)
            c, m3 = item()
            ok("확대 — 상자 비율이 그대로", close(c["ar"], c["nat"], 0.01), f'{c["ar"]} vs {c["nat"]}')
            ok("확대 — 자리·크기가 폭 기준으로 그대로",
               close(a["xw"], c["xw"], 1.2) and close(a["yw"], c["yw"], 1.2) and close(a["ww"], c["ww"], 1.2),
               f'x {a["xw"]}→{c["xw"]} · y {a["yw"]}→{c["yw"]} · w {a["ww"]}→{c["ww"]}')
            page.screenshot(path=str(SHOT / "v132_landscape_zoom.png"))

            # ── 3. 예전(v1.3.1) 저장값 — 세로에서 잡은 자리 ─────────────────
            print("\n[3] 예전 저장값(u 없음) — 세로에서 잡은 자리")
            seed({"x": 56, "y": 26, "w": 36, "h": 71.7})
            to_portrait()
            a2, _ = item()
            ok("예전 값 — 세로 화면에서 원본 비율로 바로잡힘", close(a2["ar"], a2["nat"], 0.01),
               f'{a2["ar"]} vs {a2["nat"]}')
            body = page.evaluate("""async () => { const d = await window.NurungjiTest.getDay('2026-11-30');
                return (d.photos || []).map(p => p.layout); }""")
            ok("예전 값 — 저장본이 새 좌표계(u:'w')로 바뀜", bool(body and body[0] and body[0].get("u") == "w"),
               json.dumps(body, ensure_ascii=False))
            to_landscape()
            b2, _ = item()
            ok("예전 값 — 가로로 돌려도 비율 그대로", close(b2["ar"], b2["nat"], 0.01), f'{b2["ar"]}')
            ok("예전 값 — 가로에서도 자리 그대로", close(a2["yw"], b2["yw"], 1.2), f'{a2["yw"]} → {b2["yw"]}')

            # ── 4. 칸 아래 끝에 붙인 사진 ──────────────────────────────────
            print("\n[4] 칸 아래 끝에 붙인 사진")
            seed({"x": 40, "y": 95, "w": 44, "h": 60, "u": "w"})
            to_portrait()
            a3, _ = item()
            ok("세로 — 칸 밖으로 나가지 않음", a3["bottom"] <= 100.5, f'아래 {a3["bottom"]}%')
            ok("세로 — 비율 그대로", close(a3["ar"], a3["nat"], 0.01), f'{a3["ar"]}')
            to_landscape()
            b3, _ = item()
            ok("가로 — 칸 밖으로 나가지 않음", b3["bottom"] <= 100.5, f'아래 {b3["bottom"]}%')
            ok("가로 — 비율 그대로", close(b3["ar"], b3["nat"], 0.01), f'{b3["ar"]}')
            page.screenshot(path=str(SHOT / "v132_landscape_bottom.png"))

            # ── 5. 기본 배치(자리 없이 아래 나란히) ─────────────────────────
            print("\n[5] 기본 배치 사진")
            seed(None)
            to_portrait()
            a4, _ = item()
            ok("기본 배치 — 세로 비율 그대로", a4 and close(a4["ar"], a4["nat"], 0.01), f'{a4 and a4["ar"]}')
            to_landscape()
            b4, _ = item()
            ok("기본 배치 — 가로 비율 그대로", b4 and close(b4["ar"], b4["nat"], 0.01), f'{b4 and b4["ar"]}')
            ok("기본 배치 — 세로·가로 비율 같음", a4 and b4 and close(a4["ar"], b4["ar"], 0.01),
               f'{a4 and a4["ar"]} / {b4 and b4["ar"]}')

            # ── 6. 한 달 PDF(가로 A4) ───────────────────────────────────────
            print("\n[6] 한 달 PDF (가로 A4) 날짜 칸")
            seed({"x": 56, "y": 17.4, "w": 36, "h": 48, "u": "w"})
            page.evaluate("""async () => { await window.NurungjiTest.buildMonthPrint(2026, 12); }""")
            page.wait_for_timeout(500)
            # 화면에 드러내기 전에 이미 사진 자리가 잡혀 있어야 한다 (숨은 장에서도 잰다, v1.3.2)
            pre = page.evaluate("""() => {
              const el = document.querySelector('#yearPrint .yw-ph.ph-free');
              return el ? { w: el.style.width, h: el.style.height, t: el.style.top } : null;
            }""")
            ok("PDF — 숨어 있는 인쇄 장에서도 사진 자리를 먼저 잡음",
               bool(pre and pre["w"] and pre["h"] and pre["t"]), json.dumps(pre, ensure_ascii=False))
            page.evaluate("""() => { document.body.classList.add('year-preview'); }""")
            page.wait_for_timeout(800)
            pdfM = page.evaluate(MEASURE_PDF)
            if pdfM["photos"]:
                free = [x for x in pdfM["photos"] if x["free"]] or pdfM["photos"]
                ok("PDF — 사진 상자 비율 = 원본 비율", all(close(x["ar"], x["nat"], 0.01) for x in free),
                   json.dumps([(x["ar"], x["nat"]) for x in free[:3]], ensure_ascii=False))
                ok("PDF — 가로 화면과 같은 폭·자리",
                   close(free[0]["ww"], a["ww"], 1.5) and close(free[0]["ww"] / max(1e-6, free[0]["yw"]), a["ww"] / max(1e-6, a["yw"]), 1.5),
                   f'PDF w {free[0]["ww"]} · y {free[0]["yw"]} / 앱 w {a["ww"]} · y {a["yw"]}')
            else:
                ok("PDF — 사진 상자를 찾음", False, "PDF 날짜 칸에 사진이 없습니다")
            ok("PDF — 머리줄에 기온 없음", pdfM["tempHeads"] == 0, f'{pdfM["tempHeads"]}칸')
            page.evaluate("""() => {
              document.body.classList.remove('year-preview');
              const h = document.querySelector('#yearPrint');
              if (h) h.classList.add('hidden');
            }""")
            page.wait_for_timeout(400)

            # ── 7. 일간 화면의 기온은 그대로 ────────────────────────────────
            print("\n[7] 일간 화면 기온")
            page.evaluate("""() => {
              const b = document.querySelector('#wdPage .wd-day[data-date="2026-11-30"]');
              if (b) { b.scrollIntoView({ block: 'center', inline: 'center' }); b.click(); }
            }""")
            page.wait_for_timeout(900)
            temp_val = page.evaluate("""() => { const el = document.querySelector('#tempInput'); return el ? el.value : ''; }""")
            ok("일간 — 기온이 그대로 보임", "최저" in (temp_val or "") and "최고" in (temp_val or ""),
               temp_val or "기온 값이 비어 있습니다")
            page.screenshot(path=str(SHOT / "v132_daily_temp.png"))

            # ── 8. 사진 배치 — 끌어 옮기기 ─────────────────────────────────
            print("\n[8] 사진 배치 — 끌어 옮기기")
            page.evaluate("""() => {
              const b = document.querySelector('.tab[data-view="week"]');
              if (b) b.click();
            }""")
            page.wait_for_timeout(500)
            page.evaluate("""() => { window.NurungjiTest.setPhotoMode(true); }""")
            page.wait_for_timeout(300)
            page.evaluate("""() => {
              const el = document.querySelector('#wdPage .wd-ph.ph-free');
              if (el) el.scrollIntoView({ block: 'center', inline: 'center' });
            }""")
            page.wait_for_timeout(300)

            def ph_rect():
                return page.evaluate("""() => {
                  const el = document.querySelector('#wdPage .wd-ph.ph-free');
                  if (!el) return null;
                  const b = el.getBoundingClientRect();
                  return { x: b.x, y: b.y, w: b.width, h: b.height };
                }""")

            r0 = ph_rect()
            if r0:
                # ① 처음 누르면 선택만 된다
                page.mouse.move(r0["x"] + r0["w"] / 2, r0["y"] + r0["h"] / 2)
                page.mouse.down(); page.mouse.up()
                page.wait_for_timeout(200)
                rsel = ph_rect()
                sel = page.evaluate("""() => window.NurungjiTest.photoDebug().sel""")
                ok("배치 — 처음 누르면 선택만 되고 자리는 그대로",
                   sel is not None and close(rsel["x"], r0["x"], 1) and close(rsel["y"], r0["y"], 1),
                   f'선택 {bool(sel)} · x {r0["x"]:.1f}→{rsel["x"]:.1f} · y {r0["y"]:.1f}→{rsel["y"]:.1f}')
                # ② 선택된 사진을 끌면 손가락 이동량만큼 1:1 로 따라온다
                page.mouse.move(rsel["x"] + rsel["w"] / 2, rsel["y"] + rsel["h"] / 2)
                page.mouse.down()
                page.mouse.move(rsel["x"] + rsel["w"] / 2 - 24, rsel["y"] + rsel["h"] / 2 + 12, steps=6)
                page.mouse.up()
                page.wait_for_timeout(600)
                r2 = ph_rect()
                ok("배치 — 끌면 이동량 그대로 (1:1)",
                   close(r2["x"] - rsel["x"], -24, 2) and close(r2["y"] - rsel["y"], 12, 2),
                   f'가로 {r2["x"] - rsel["x"]:.1f}px · 세로 {r2["y"] - rsel["y"]:.1f}px')
                lay = page.evaluate("""async () => {
                  const d = await window.NurungjiTest.getDay('2026-11-30');
                  return (d.photos || []).map(p => p.layout || null);
                }""")
                ok("배치 — 저장본이 새 좌표계(u:'w')", bool(lay and lay[0] and lay[0].get("u") == "w"),
                   json.dumps(lay, ensure_ascii=False))
            else:
                ok("배치 — 사진을 찾음", False, "사진이 없습니다")
            e1, _ = item()
            page.set_viewport_size({"width": 915, "height": 412})
            page.wait_for_timeout(900)
            d, _ = item()
            ok("배치 — 옮긴 자리가 가로 화면에서도 그대로",
               d and close(e1["xw"], d["xw"], 1.2) and close(e1["yw"], d["yw"], 1.2),
               f'x {e1 and e1["xw"]}→{d and d["xw"]} · y {e1 and e1["yw"]}→{d and d["yw"]}')
            ok("배치 — 끌어 옮긴 뒤에도 비율 그대로", d and close(d["ar"], d["nat"], 0.01), f'{d and d["ar"]}')
            page.screenshot(path=str(SHOT / "v132_landscape_dragged.png"))

            ok("콘솔 오류 없음", not errs, "; ".join(errs[:3]))

            # 세로 / 가로 비교 미리보기
            if (SHOT / "v132_portrait_photo.png").exists() and (SHOT / "v132_landscape_photo.png").exists():
                join_shots(SHOT / "v132_portrait_photo.png", SHOT / "v132_landscape_photo.png",
                           SHOT / "v132_photo_portrait_vs_landscape.png")
            browser.close()
    finally:
        httpd.shutdown()

    print("\n%d개 점검 · 실패 %d개" % (len(checks), len(fails)))
    if fails:
        for f in fails:
            print("  ❌", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
