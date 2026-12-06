#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🔍 v1.3.12 — 주간 종이 사진 화질 + 두 손가락 확대 초점 점검 (Playwright)

    python3 tools/test_week_photo_v1312.py

사용자 제보
  1. "첫번째가 원본이고 두번째가 주간화면에서 보는 사진인데 왜 이렇게 사진이 깨져보이지"
     — 문서 사진(글자가 빽빽한 A4 스캔)을 주간 종이 보기에서 보면 글자가 뭉개졌다.
     원인: 주간 화면이 목록용 썸네일(긴 변 240px)을 그대로 그렸다.
  2. "화면확대시 손가락으로 확대를하면 내가 터치한곳에서 확대가 되는게 아니라 사이드쪽에서
     확대가되면서 들어와" — 두 손가락 확대가 종이 왼쪽 위 기준이라 손가락 아래 내용이 밀렸다.

확인하는 것
  A. 주간 종이 사진이 원본(또는 2000px 사본)으로 그려지는지 — naturalWidth 로 직접 잰다
     · 1000×1600 문서 사진 → 그대로 1000×1600 (썸네일 240 아님)
     · 3000×2400 큰 사진 → 2000×1600 사본 (원본 픽셀을 남기고 폰 메모리를 지키는 상한)
     · 사진마다 data-q="screen" 으로 갈아 끼워졌는지
  B. 화면에 그려지는 크기보다 원본 픽셀이 많은지 (확대해도 다시 그릴 픽셀이 남는지)
  C. 두 손가락 확대 — 손가락 중간점 아래의 종이 지점이 그 자리에 머무는지 (화면 좌표로 잰다)
     · 오른쪽을 짚고 벌렸을 때 왼쪽 기준으로 커지던 증상이 사라졌는지
     · 이미 옆으로 밀어 본 상태에서도 같은지 · 다시 오므리면 제자리로 오는지
  D. ＋ 버튼 확대도 화면 가운데를 기준으로 하는지
"""
import functools
import http.server
import json
import math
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
PORT = 8931

FIXED_DATE = r"""(() => {
  const OFFSET = new Date('2026-12-04T19:40:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""

# 문서 사진(글자 빽빽) + 아주 큰 사진(3000×2400)을 심는다.
SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
      const st = q.result.transaction ? null : null;
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });

  const toBlob = (b64, mime) => {
    const bin = atob(b64); const u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    return new Blob([u8], { type: mime });
  };
  const makeThumb = blob => new Promise(res => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 240 / Math.max(img.naturalWidth, img.naturalHeight));
      const c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(img.naturalWidth * k));
      c.height = Math.max(1, Math.round(img.naturalHeight * k));
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      c.toBlob(b => res(b), 'image/jpeg', 0.7);
    };
    img.src = url;
  });
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});

  const recs = [], rows = [];
  const add = async (date, name, blob, w, h) => {
    const thumb = await makeThumb(blob);
    const id = 'q-' + name;
    recs.push({ id, day: date, cat: 'day', blob, thumb, w, h, ts: Date.now() });
    return { id, w, h, ts: Date.now() };
  };

  // 오늘(12.04) — 문서 사진 한 장 (글자가 빽빽한 스캔)
  const docBlob = toBlob(opt.docB64, 'image/jpeg');
  const p1 = await add('2026-12-04', 'doc', docBlob, opt.docW, opt.docH);
  rows.push(mk('2026-12-04', {
    shift: 'morning', weather: 'cloud',
    memo: '성과급 퇴직연금 적립 의사확인서 제출.',
    schedules: [{ id: 's1', time: '09:00', title: '오전 근무', done: true }],
    photos: [p1]
  }));

  // 12.02 — 아주 큰 사진 (긴 변 3000 — 2000px 사본으로 갈아 끼우는지)
  const bigBlob = await new Promise(res => {
    const c = document.createElement('canvas'); c.width = 3000; c.height = 2400;
    const g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, 3000, 2400);
    g.fillStyle = '#243';
    for (let i = 0; i < 60; i++) g.fillRect(120, 90 + i * 36, 2760 * (0.4 + (i % 7) * 0.08), 10);
    c.toBlob(b => res(b), 'image/jpeg', 0.92);
  });
  const p2 = await add('2026-12-02', 'big', bigBlob, 3000, 2400);
  rows.push(mk('2026-12-02', { memo: '큰 사진 한 장.', photos: [p2] }));

  await new Promise(r => { const t = db.transaction(['days', 'photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    recs.forEach(p => t.objectStore('photos').put(p));
    t.oncomplete = r; });
  db.close();
  return { doc: [opt.docW, opt.docH], big: [3000, 2400] };
}"""

MEASURE_PHOTOS = r"""() => {
  const page = document.querySelector('#wdPage');
  const scaleOf = el => { const m = (getComputedStyle(el).transform || '').match(/matrix\(([^)]+)\)/);
    return m ? parseFloat(m[1].split(',')[0]) : 1; };
  const out = { pq: page ? (page.dataset.pq || '') : '', zoom: page ? scaleOf(page) : 1, imgs: [] };
  document.querySelectorAll('#wdPage img[data-pid]').forEach(im => {
    const cell = im.closest('.wd-day');
    const r = im.getBoundingClientRect();
    out.imgs.push({
      pid: im.dataset.pid, date: cell ? cell.dataset.date : '', q: im.dataset.q || '',
      nw: im.naturalWidth, nh: im.naturalHeight,
      w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10,
      src: (im.currentSrc || im.src).slice(0, 5)
    });
  });
  return out;
}"""

# 핀치 — 두 손가락 이벤트를 실제로 만들어 보낸다 (touchstart → touchmove → touchend)
PINCH = r"""async (args) => {
  const el = document.querySelector('#wdScroll');
  const page = document.querySelector('#wdPage');
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const mk = (id, x, y) => new Touch({ identifier: id, target: el, clientX: x, clientY: y });
  const fire = (type, touches) => el.dispatchEvent(new TouchEvent(type, {
    touches, targetTouches: touches, changedTouches: touches, bubbles: true, cancelable: true
  }));
  const r0 = page.getBoundingClientRect();
  const frac = (fx, rect) => (fx - rect.left) / rect.width;   // 초점 아래 ‘종이 위 비율’
  const out = {};
  const p0 = [args.x - args.d0 / 2, args.x + args.d0 / 2];
  fire('touchstart', [mk(1, p0[0], args.y), mk(2, p0[1], args.y)]);
  out.frac0 = frac(args.x, r0);
  out.scrollLeft0 = el.scrollLeft;
  out.rect0 = { w: Math.round(r0.width * 10) / 10, left: Math.round(r0.left * 10) / 10 };
  // 두 손가락을 중간점은 그대로 두고 벌린다
  const step = Math.max(1, Math.round(args.steps || 1));
  for (let i = 1; i <= step; i++) {
    const d = args.d0 + (args.d1 - args.d0) * i / step;
    fire('touchmove', [mk(1, args.x - d / 2, args.y), mk(2, args.x + d / 2, args.y)]);
    await wait(16);
  }
  fire('touchend', []);
  await wait(120);
  const r1 = page.getBoundingClientRect();
  out.frac1 = frac(args.x, r1);
  out.scrollLeft1 = el.scrollLeft;
  out.rect1 = { w: Math.round(r1.width * 10) / 10, left: Math.round(r1.left * 10) / 10 };
  out.zoom = (() => { const m = (getComputedStyle(page).transform || '').match(/matrix\(([^)]+)\)/);
    return m ? parseFloat(m[1].split(',')[0]) : 1; })();
  return out;
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def doc_image():
    """글자가 빽빽한 ‘문서 사진’ — 흰 A4 에 작은 글씨를 줄줄이 찍은 1000×1600 JPEG."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1000, 1600
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    font = None
    for p in ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            font = ImageFont.truetype(p, 21)
            break
    d.rectangle([0, 0, W, 110], fill=(236, 238, 232))
    d.text((40, 34), "성과급 퇴직연금 적립 의사확인서", fill=(20, 30, 25), font=font)
    lines = [
        "1. 본인은 2026년도 성과급 중 일부를 퇴직연금 계좌에 추가 적립하는 것에 동의합니다.",
        "2. 적립 금액은 회사 급여 규정 및 노사 합의에 따라 정산된 금액으로 합니다.",
        "3. 적립 시기는 성과급 지급일로부터 14일 이내로 하며, 운용 지시는 별도로 제출합니다.",
        "4. 본 확인서의 내용을 숙지하였고, 이의가 없음을 확인합니다.",
        "5. 개인정보(주민등록번호·계좌번호)는 적립 업무 목적으로만 사용됩니다.",
        "6. 문의처: 인사팀 퇴직연금 담당 (내선 1234)",
    ]
    y = 150
    for ln in lines:
        d.text((40, y), ln, fill=(30, 34, 32), font=font)
        y += 48
    y += 20
    d.line([40, y, W - 40, y], fill=(120, 120, 120), width=2)
    y += 24
    for i in range(28):
        d.text((40, y), f"  세부 산정 내역 {i + 1:02d}   금액 및 비율 확인란   ................", fill=(70, 74, 72), font=font)
        y += 34
    y += 30
    d.text((620, y), "2026. 12. 04.", fill=(20, 20, 20), font=font)
    d.text((640, y + 44), "신 청 인 : (서명)", fill=(20, 20, 20), font=font)
    out = ROOT / "preview_run" / "v1312_doc.png"
    out.parent.mkdir(exist_ok=True)
    im.save(out, quality=94)
    return im, out


def main():
    from playwright.sync_api import sync_playwright
    import base64

    SHOT.mkdir(exist_ok=True)
    fails, checks = [], []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)
        print(("  ✅ " if cond else "  ❌ ") + name + (("  — " + detail) if detail else ""))

    doc_im, doc_path = doc_image()
    doc_b64 = base64.b64encode(doc_path.read_bytes()).decode()

    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.add_init_script(FIXED_DATE)   # 오늘 날짜와 상관없이 같은 주로 고정
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            info = page.evaluate(SEED, {"docB64": doc_b64, "docW": doc_im.width, "docH": doc_im.height})
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.wait_for_timeout(400)
            page.evaluate("""() => { const b = document.querySelector('.tab[data-view="week"]'); if (b) b.click(); }""")
            page.wait_for_timeout(500)
            page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
            # 처음에는 썸네일 → 곧바로 원본으로 갈아 끼워진다
            page.wait_for_function("""() => {
                const p = document.querySelector('#wdPage');
                return p && p.dataset.pq === 'screen';
            }""", timeout=20000)
            page.wait_for_timeout(500)
            m = page.evaluate(MEASURE_PHOTOS)

            # ── A. 주간 종이 사진이 원본 화질인가 ─────────────────────────
            print("\n[A] 주간 종이 사진 화질 (목록용 썸네일 240px 이 아닌가)")
            doc = [x for x in m["imgs"] if x["pid"] == "q-doc"]
            big = [x for x in m["imgs"] if x["pid"] == "q-big"]
            ok("문서 사진이 주간 칸에 있음", bool(doc), json.dumps(doc, ensure_ascii=False))
            ok("큰 사진이 주간 칸에 있음", bool(big), json.dumps(big, ensure_ascii=False))
            if doc:
                d0 = doc[0]
                ok("문서 사진 — 원본 크기 그대로 (1000×1600)", d0["nw"] == info["doc"][0] and d0["nh"] == info["doc"][1],
                   f'{d0["nw"]}×{d0["nh"]}')
                ok("문서 사진 — 썸네일(240)이 아님", min(d0["nw"], d0["nh"]) > 240, f'{d0["nw"]}×{d0["nh"]}')
                ok("문서 사진 — 고화질로 갈아 끼워짐(data-q)", d0["q"] == "screen", d0["q"])
                # 화면에 그려지는 크기(기기 픽셀)보다 원본 픽셀이 많은가 = 확대해도 다시 그릴 픽셀이 남는다
                need = d0["w"] * 2
                ok("문서 사진 — 그려지는 픽셀보다 원본 픽셀이 많음", d0["nw"] >= need * 0.99,
                   f'원본 {d0["nw"]}px ≥ 화면 {d0["w"]}×2dpr = {need:.0f}px')
            if big:
                b0 = big[0]
                ok("큰 사진 — 2000px 사본으로 줄여 씀 (3000 → 2000)", b0["nw"] == 2000 and b0["nh"] == 1600,
                   f'{b0["nw"]}×{b0["nh"]}')
                ok("큰 사진 — 고화질로 갈아 끼워짐(data-q)", b0["q"] == "screen", b0["q"])
            ok("페이지 사진 화질 상태 = screen", m["pq"] == "screen", m["pq"])
            ok("JS 오류 없음 (화질)", not errs, "; ".join(errs[:3]))

            page.locator('#wdPage .wd-day[data-date="2026-12-04"]').screenshot(
                path=str(SHOT / "v1312_doc_cell.png"))
            page.locator("#wdPage").screenshot(path=str(SHOT / "v1312_week_page.png"))

            # ── C. 두 손가락 확대 — 짚은 곳이 제자리에 ────────────────────
            print("\n[C] 두 손가락 확대 — 손가락 중간점 아래 종이가 그 자리에 머무는가")
            # 화면 폭 412 에서 종이(900px 기준)가 옆으로 넘치므로 왼쪽부터 오른쪽까지 짚어 본다
            cases = [
                ("왼쪽을 짚고 벌리기", 90, 400, 80, 200),
                ("가운데를 짚고 벌리기", 206, 400, 80, 200),
                ("오른쪽을 짚고 벌리기", 340, 400, 80, 200),
            ]
            for name, fx, fy, d0, d1 in cases:
                page.evaluate("""() => { const el = document.querySelector('#wdScroll'); el.scrollLeft = 0; el.scrollTop = 0;
                    window.NurungjiTest.weekZoomTo(1); }""")
                page.wait_for_timeout(300)
                r = page.evaluate(PINCH, {"x": fx, "y": fy, "d0": d0, "d1": d1, "steps": 6})
                moved = abs(r["frac1"] - r["frac0"])
                ok(f"{name} — 짚은 지점이 그 자리에 (오차 {moved * 100:.2f}%p)", moved <= 0.006,
                   f'종이 위 {r["frac0"] * 100:.1f}% → {r["frac1"] * 100:.1f}% · 배율 {r["zoom"]:.2f}')
                ok(f"{name} — 배율이 손가락 거리비({d1 / d0:.1f}배)만큼 커짐",
                   abs(r["rect1"]["w"] / r["rect0"]["w"] - d1 / d0) <= 0.06,
                   f'종이 폭 {r["rect0"]["w"]} → {r["rect1"]["w"]}px')

            # 오른쪽을 짚었을 때는 스크롤이 그쪽으로 함께 옮겨 가야 한다 (예전엔 0 그대로 = 왼쪽 기준 확대)
            page.evaluate("""() => { const el = document.querySelector('#wdScroll'); el.scrollLeft = 0; window.NurungjiTest.weekZoomTo(1); }""")
            page.wait_for_timeout(250)
            r = page.evaluate(PINCH, {"x": 340, "y": 400, "d0": 80, "d1": 200, "steps": 6})
            ok("오른쪽 확대 — 스크롤이 그 지점으로 함께 이동", r["scrollLeft1"] > 40,
               f'scrollLeft {r["scrollLeft0"]} → {r["scrollLeft1"]}')
            page.evaluate("""() => { const el = document.querySelector('#wdScroll'); el.scrollLeft = 0; window.NurungjiTest.weekZoomTo(1); }""")
            page.wait_for_timeout(250)

            # 이미 옆으로 밀어 본 상태에서도 같은가
            print("\n[C-2] 옆으로 밀어 본 상태(스크롤 120)에서 확대")
            page.evaluate("""() => { const el = document.querySelector('#wdScroll'); window.NurungjiTest.weekZoomTo(1);
                el.scrollLeft = 120; }""")
            page.wait_for_timeout(300)
            r = page.evaluate(PINCH, {"x": 260, "y": 420, "d0": 80, "d1": 200, "steps": 6})
            ok("스크롤된 상태 — 짚은 지점이 그 자리에", abs(r["frac1"] - r["frac0"]) <= 0.008,
               f'{r["frac0"] * 100:.1f}% → {r["frac1"] * 100:.1f}% · scrollLeft {r["scrollLeft0"]} → {r["scrollLeft1"]}')

            # 다시 오므리면 배율 1 로 돌아오고 스크롤도 처음으로
            print("\n[C-3] 다시 오므리기 (2.0배 → 1.0배)")
            r = page.evaluate(PINCH, {"x": 260, "y": 420, "d0": 200, "d1": 80, "steps": 6})
            z = page.evaluate("() => window.NurungjiTest.weekDebug().zoom")
            sl = page.evaluate("() => document.querySelector('#wdScroll').scrollLeft")
            slmax = page.evaluate("() => { const el = document.querySelector('#wdScroll');\n                return Math.max(0, el.scrollWidth - el.clientWidth); }")
            ok("오므리면 배율 1.0", abs(z - 1) < 0.02, f"{z}")
            ok("오므리면 짚은 지점도 그 자리", abs(r["frac1"] - r["frac0"]) <= 0.012,
               f'{r["frac0"] * 100:.1f}% → {r["frac1"] * 100:.1f}%')
            ok("오므리면 종이가 화면보다 넓지 않게 스크롤이 한계 안", 0 <= sl <= slmax + 1,
               f"scrollLeft {sl} / 한계 {slmax}")

            # ── D. ＋ 버튼 — 화면 가운데 기준 ─────────────────────────────
            print("\n[D] ＋ 버튼 확대 — 화면 가운데 기준")
            page.evaluate("""() => { const el = document.querySelector('#wdScroll'); el.scrollLeft = 0; window.NurungjiTest.weekZoomTo(1); }""")
            page.wait_for_timeout(300)
            c0 = page.evaluate("""() => {
                const sc = document.querySelector('#wdScroll'); const sr = sc.getBoundingClientRect();
                const pg = document.querySelector('#wdPage'); const r = pg.getBoundingClientRect();
                const m = (getComputedStyle(pg).transform || '').match(/matrix\(([^)]+)\)/);
                return { f: (sr.left + sr.width / 2 - r.left) / r.width, zoom: m ? parseFloat(m[1].split(',')[0]) : 1 };
            }""")
            page.click("#wzIn")
            page.wait_for_timeout(600)
            c1 = page.evaluate("""() => {
                const sc = document.querySelector('#wdScroll'); const sr = sc.getBoundingClientRect();
                const pg = document.querySelector('#wdPage'); const r = pg.getBoundingClientRect();
                const m = (getComputedStyle(pg).transform || '').match(/matrix\(([^)]+)\)/);
                return { f: (sr.left + sr.width / 2 - r.left) / r.width, zoom: m ? parseFloat(m[1].split(',')[0]) : 1 };
            }""")
            ok("＋ 버튼 — 화면 가운데 지점이 그 자리에", abs(c1["f"] - c0["f"]) <= 0.01,
               f'{c0["f"] * 100:.1f}% → {c1["f"] * 100:.1f}%')
            ok("＋ 버튼 — 배율이 커짐", c1["zoom"] > c0["zoom"] * 1.2,
               f'{c0["zoom"]:.3f} → {c1["zoom"]:.3f}')

            ok("JS 오류 없음 (전체)", not errs, "; ".join(errs[:3]))
            page.close()
            browser.close()
    finally:
        httpd.shutdown()

    print("\n" + "=" * 64)
    passed = sum(1 for c in checks if c[1])
    print(f"결과: {passed}/{len(checks)} 통과")
    if fails:
        print("실패:")
        for f in fails:
            print("  ·", f)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
