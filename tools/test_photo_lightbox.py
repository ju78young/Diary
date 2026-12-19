#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📷 사진 원본 화질 · 크게 보기(확대) 점검 (Playwright · v1.3.3)

    python3 tools/test_photo_lightbox.py

사용자 제보: "다이어리 사진첨부한게 화질이 안좋네. 사진확대도 안되고
              윈본캡쳐할때는 볼수있는데. 다이어리에 첨부만하면 글자같은건 확인불가능 수준으로 바뀌니"

확인하는 것
  1. 일간(날짜별) 사진을 넣으면 **원본 해상도·원본 바이트 그대로** 보관되는가
     (긴 변 1080px·JPEG 0.78 로 줄던 v1.3.2 동작이 사라졌는지)
  2. 자르기(✂️)도 원본 픽셀 크기를 그대로 유지하는가
  3. 주간(종이) 다이어리 · 일간 · 월별 메모 · ○월 메모 장 어디서든
     사진을 톡하면 **크게 보기(라이트박스)** 가 열리는가
  4. 크게 보기에서 ＋ － 1:1 맞춤 버튼 · 더블탭 · 두 손가락 확대 · 끌어 옮기기 · 닫기가 되는가
  5. 크게 보기에 **원본 해상도** 사진이 올라오는가 (썸네일 240px 이 아니라)
  6. `🖼️ 사진 배치` 가 켜져 있을 때는 예전처럼 선택·이동만 되고 크게 보기는 열리지 않는가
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
TMP = ROOT / "preview_run" / "tmp"
PORT = 8896

# 점검용 사진 — 폰 캡처와 같은 세로로 긴 원본(1440 × 3088). 글자가 읽히는지가 핵심.
PHOTO_W, PHOTO_H = 1440, 3088
# ‘원본 화질이면 읽히고, 1080px 로 줄이면 뭉개지는’ 작은 글씨 줄
TEXT_ROWS = ["2026년 11월 관리비 187,400원", "전기 42,300 · 수도 18,900 · 난방 96,200",
             "납기일 2026-12-15  (자동이체)"]
TEXT_SIZE = 26

SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const blob = await (await fetch(opt.url)).blob();
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const rows = [
    mk(opt.date, { weather: 'sunny', memo: '관리비 캡처 첨부',
      photos: [{ id: 'pcap', w: opt.w, h: opt.h, ts: Date.now() }],
      schedules: [{ id: 'a1', time: '09:00', title: '관리비 자동이체 확인', done: false }] }),
    mk('2026-11-29', { memo: '전날' })
  ];
  await new Promise(r => { const t = db.transaction(['days','photos','memos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    t.objectStore('photos').put({ id: 'pcap', day: opt.date, cat: 'day', blob, thumb: blob,
      w: opt.w, h: opt.h, ts: Date.now() });
    t.objectStore('memos').put({ month: opt.month, note: '11월 결산', items: [
      { id: 'm1', type: 'photo', photoId: 'pcap', ar: opt.w / opt.h, x: 6, y: 8, w: 34, h: 34 * (297/210) / (opt.w/opt.h), z: 1 }] });
    t.oncomplete = r; });
  db.close(); return true;
}
"""

MEASURE = r"""() => {
  const view = document.querySelector('#lbView');
  const img = document.querySelector('#lbImg');
  const out = { open: !document.querySelector('#lightbox').classList.contains('hidden'),
    count: document.querySelector('#lbCount').textContent.trim(),
    label: document.querySelector('#lbZoomVal').textContent.trim(),
    transform: img.style.transform, nat: [img.naturalWidth, img.naturalHeight],
    fit: [img.clientWidth, img.clientHeight], view: view ? [view.clientWidth, view.clientHeight] : [0, 0] };
  return out;
}
"""


def make_photo(path):
    """점검용 원본 사진 — 세로로 긴 캡처, 작은 글씨 3줄(원본에서만 읽히는 크기)"""
    im = Image.new("RGB", (PHOTO_W, PHOTO_H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, PHOTO_W, 170], fill=(18, 58, 107))
    d.text((40, 60), "11월 관리비 고지서", fill=(255, 255, 255))
    y = 260
    for row in TEXT_ROWS:
        d.text((60, y), row, fill=(20, 20, 20))
        d.line([(60, y + 46), (PHOTO_W - 60, y + 46)], fill=(200, 200, 200), width=2)
        y += 96
    for i in range(12):
        d.line([(60, 900 + i * 150), (PHOTO_W - 60, 900 + i * 150)], fill=(190, 190, 190), width=2)
        d.text((60, 915 + i * 150), f"항목 {i + 1}", fill=(60, 60, 60))
    im.save(path, "JPEG", quality=95)
    return path


def data_url(path):
    import base64
    b = pathlib.Path(path).read_bytes()
    return "data:image/jpeg;base64," + base64.b64encode(b).decode("ascii")


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    sample = make_photo(TMP / "capture_1440x3088.jpg")
    sample_size = sample.stat().st_size
    sample_url = data_url(sample)
    fails, checks = [], []

    def ok(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        if not cond:
            fails.append(name)
        print(("  ✅ " if cond else "  ❌ ") + name + (("  — " + detail) if detail else ""))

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

            def seed():
                page.evaluate(SEED, {"url": sample_url, "w": PHOTO_W,
                                     "h": PHOTO_H, "date": "2026-11-30", "month": "2026-11"})
                page.reload(wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
                page.evaluate("""() => { const b = document.querySelector('.tab[data-view="week"]'); if (b) b.click(); }""")
                page.wait_for_timeout(500)

            def lb():
                return page.evaluate("() => window.NurungjiTest.lightboxDebug()")

            def close_lb():
                page.evaluate("""() => { const b = document.querySelector('#lightbox [data-close="lightbox"]'); if (b) b.click(); }""")
                page.wait_for_timeout(250)

            # ── 1. 일간 사진 — 원본 해상도·원본 바이트 ─────────────────────────
            print("\n[1] 일간 사진 원본 화질 (파일 그대로 보관)")
            seed()
            page.evaluate("""() => window.NurungjiTest.goDay('2026-11-30')""")
            page.wait_for_timeout(700)
            # v1.7.8 — 기본값이 '용량 최적화'라, 이 점검(v1.3.3 원본 화질 그대로)은 원본 모드를 고른 뒤 확인한다
            page.evaluate("""() => window.NurungjiTest.setPhotoSaveMode('original')""")
            page.wait_for_timeout(200)
            page.set_input_files("#photoInput", str(sample))
            page.wait_for_timeout(1800)
            day = page.evaluate("""async () => await window.NurungjiTest.getDay('2026-11-30')""")
            photos = (day or {}).get("photos") or []
            added = [p for p in photos if p.get("id") != "pcap"]
            ok("일간 — 사진이 추가됨", bool(added), f'{len(photos)}장')
            if added:
                meta = page.evaluate(
                    "(id) => window.NurungjiTest.photoMeta(id)", added[0]["id"])
                meta2 = page.evaluate(
                    "(id) => window.NurungjiTest.photoMeta(id)", "pcap")
                ok("일간 — 저장 해상도가 원본 그대로 (1440×3088)",
                   added[0].get("w") == PHOTO_W and added[0].get("h") == PHOTO_H,
                   f'{added[0].get("w")}×{added[0].get("h")}')
                ok("일간 — 다시 압축하지 않고 고른 파일 그대로 (바이트 동일)",
                   meta and meta["size"] == sample_size,
                   f'저장 {meta and meta["size"]}B · 원본 {sample_size}B')
                ok("일간 — 형식도 원본(jpeg)", meta and "jpeg" in (meta.get("type") or ""),
                   str(meta and meta.get("type")))
                ok("일간 — 미리 넣어 둔 캡처도 그대로 (회귀 없음)",
                   meta2 and meta2["w"] == PHOTO_W and meta2["h"] == PHOTO_H,
                   f'{meta2 and (meta2["w"], meta2["h"])}')

            # ── 2. 일간 화면에서 사진을 톡 → 크게 보기 ───────────────────────
            print("\n[2] 일간 화면 — 사진을 누르면 크게 보기")
            page.evaluate("""() => { const el = document.querySelector('#photoGrid .photo-thumb'); if (el) el.scrollIntoView({block:'center'}); }""")
            page.wait_for_timeout(300)
            page.evaluate("""() => { const el = document.querySelector('#photoGrid .photo-thumb'); if (el) el.click(); }""")
            page.wait_for_timeout(900)
            s = lb()
            ok("일간 — 크게 보기가 열림", s["open"], json.dumps(s, ensure_ascii=False)[:160])
            ok("일간 — 크게 보기에 원본 해상도 사진이 올라옴 (썸네일 아님)",
               s["nat"]["w"] == PHOTO_W and s["nat"]["h"] == PHOTO_H, f'{s["nat"]}')
            ok("일간 — 처음은 화면에 맞춤 (배율 1·맞춤 표시)", abs(s["s"] - 1) < 0.001 and s["label"] == "맞춤",
               f'{s["s"]} · {s["label"]}')
            page.screenshot(path=str(SHOT / "v133_lightbox_fit.png"))

            # ── 3. ＋ － 1:1 맞춤 버튼 ───────────────────────────────────────
            print("\n[3] 크게 보기 — ＋ － 1:1 맞춤 버튼")
            page.click("#lbZoomIn")
            page.wait_for_timeout(250)
            s1 = lb()
            ok("＋ — 1.5배로 확대", s1["s"] > 1.4, f'{s1["s"]:.2f}')
            page.screenshot(path=str(SHOT / "v133_lightbox_zoom.png"))
            page.click("#lbZoomIn")
            page.wait_for_timeout(200)
            s2 = lb()
            ok("＋ — 한 번 더 확대", s2["s"] > s1["s"] + 0.2, f'{s1["s"]:.2f} → {s2["s"]:.2f}')
            page.click("#lbZoomOut")
            page.wait_for_timeout(200)
            s3 = lb()
            ok("－ — 다시 축소", s3["s"] < s2["s"] - 0.2, f'{s2["s"]:.2f} → {s3["s"]:.2f}')
            page.click("#lbZoomOne")
            page.wait_for_timeout(250)
            s4 = lb()
            ok("1:1 — 원본 1픽셀 = 화면 1픽셀 배율", abs(s4["s"] - s4["one"]) < 0.05 and s4["label"] == "1:1",
               f's {s4["s"]:.2f} · one {s4["one"]:.2f} · {s4["label"]}')
            ok("1:1 — 원본 1440픽셀이 화면 폭에 그대로 (축소 없음)",
               s4["s"] * s4["fit"]["w"] * 2 >= 1400, f'{s4["s"] * s4["fit"]["w"] * 2:.0f}px 폭')
            page.screenshot(path=str(SHOT / "v133_lightbox_one_to_one.png"))
            page.click("#lbZoomFit")
            page.wait_for_timeout(200)
            s5 = lb()
            ok("맞춤 — 배율 1로 되돌림", abs(s5["s"] - 1) < 0.001 and s5["label"] == "맞춤", f'{s5["s"]}')

            # ── 4. 더블탭 · 끌어 옮기기 ─────────────────────────────────────
            print("\n[4] 크게 보기 — 더블탭 확대 · 끌어 옮기기")
            box = page.evaluate("""() => { const r = document.querySelector('#lbImg').getBoundingClientRect();
                return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }""")
            page.mouse.dblclick(box["x"], box["y"])
            page.wait_for_timeout(500)
            d1 = lb()
            ok("더블탭 — 확대됨", d1["s"] > 1.5, f'{d1["s"]:.2f}배 · {d1["label"]}')
            x0, y0 = d1["x"], d1["y"]
            page.mouse.move(box["x"], box["y"])
            page.mouse.down()
            page.mouse.move(box["x"] - 60, box["y"] - 40, steps=8)
            page.mouse.up()
            page.wait_for_timeout(400)
            d2 = lb()
            ok("끌어 옮기기 — 사진이 손가락을 따라 이동", abs(d2["x"] - x0) > 20 or abs(d2["y"] - y0) > 20,
               f'x {x0:.0f}→{d2["x"]:.0f} · y {y0:.0f}→{d2["y"]:.0f}')
            ok("끌어 옮기기 — 사진이 판 밖으로 완전히 나가지 않음",
               abs(d2["x"]) <= d2["fit"]["w"] * d2["s"] / 2 + 1 and abs(d2["y"]) <= d2["fit"]["h"] * d2["s"] / 2 + 1,
               f'x {d2["x"]:.0f} · y {d2["y"]:.0f} · 상자 {d2["fit"]}')
            ok("끌어 옮긴 뒤에도 크게 보기가 닫히지 않음", d2["open"])
            page.screenshot(path=str(SHOT / "v133_lightbox_dragged.png"))
            page.mouse.dblclick(box["x"], box["y"])
            page.wait_for_timeout(450)
            d3 = lb()
            ok("더블탭 — 다시 화면 맞춤", abs(d3["s"] - 1) < 0.05, f'{d3["s"]:.2f}')

            # ── 5. 두 손가락 확대 (핀치) ───────────────────────────────────
            print("\n[5] 크게 보기 — 두 손가락 확대")
            page.evaluate("""() => {
              const view = document.querySelector('#lbView');
              const r = view.getBoundingClientRect();
              const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
              const fire = (type, id, x, y) => view.dispatchEvent(new PointerEvent(type, {
                pointerId: id, pointerType: 'touch', isPrimary: id === 11, bubbles: true, cancelable: true,
                clientX: x, clientY: y }));
              fire('pointerdown', 11, cx - 40, cy);
              fire('pointerdown', 12, cx + 40, cy);
              for (let i = 1; i <= 8; i++) {
                fire('pointermove', 11, cx - 40 - i * 18, cy);
                fire('pointermove', 12, cx + 40 + i * 18, cy);
              }
              fire('pointerup', 11, cx - 184, cy);
              fire('pointerup', 12, cx + 184, cy);
            }""")
            page.wait_for_timeout(400)
            f1 = lb()
            ok("두 손가락 — 벌리면 확대됨", f1["s"] > 1.5, f'{f1["s"]:.2f}배')
            page.evaluate("""() => {
              const view = document.querySelector('#lbView');
              const r = view.getBoundingClientRect();
              const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
              const fire = (type, id, x, y) => view.dispatchEvent(new PointerEvent(type, {
                pointerId: id, pointerType: 'touch', isPrimary: id === 11, bubbles: true, cancelable: true,
                clientX: x, clientY: y }));
              fire('pointerdown', 21, cx - 160, cy);
              fire('pointerdown', 22, cx + 160, cy);
              for (let i = 1; i <= 8; i++) {
                fire('pointermove', 21, cx - 160 + i * 18, cy);
                fire('pointermove', 22, cx + 160 - i * 18, cy);
              }
              fire('pointerup', 21, cx, cy);
              fire('pointerup', 22, cx, cy);
            }""")
            page.wait_for_timeout(400)
            f2 = lb()
            ok("두 손가락 — 오므리면 화면 맞춤으로 돌아옴", f2["s"] < 1.05, f'{f2["s"]:.2f}배')

            # ── 6. 닫기 (✕ · 배경) ─────────────────────────────────────────
            print("\n[6] 크게 보기 — 닫기")
            page.click("#lightbox [data-close=\"lightbox\"]")
            page.wait_for_timeout(300)
            ok("✕ — 닫힘", not lb()["open"])
            page.evaluate("""() => { const el = document.querySelector('#photoGrid .photo-thumb'); if (el) el.click(); }""")
            page.wait_for_timeout(700)
            ok("다시 열기 — 열림", lb()["open"])
            page.mouse.click(20, 500)          # 사진 바깥 배경
            page.wait_for_timeout(400)
            ok("배경 탭 — 닫힘", not lb()["open"])

            # ── 7. 주간(종이) 다이어리에서 사진 톡 → 크게 보기 ──────────────
            print("\n[7] 주간 종이 다이어리 — 사진 톡하면 크게 보기")
            seed()
            page.wait_for_timeout(600)
            has_ph = page.evaluate("() => !!document.querySelector('#wdPage .wd-ph')")
            ok("주간 — 날짜 칸에 사진이 보임", has_ph)
            clicked = page.evaluate("""() => {
              const el = document.querySelector('#wdPage .wd-ph');
              if (!el) return null;
              const r = el.getBoundingClientRect();
              el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true,
                clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
              return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
            }""")
            page.wait_for_timeout(800)
            w = lb()
            ok("주간 — 사진을 톡하면 크게 보기가 열림", w["open"], json.dumps(w, ensure_ascii=False)[:140])
            ok("주간 — 원본 해상도로 열림", w["nat"]["w"] == PHOTO_W and w["nat"]["h"] == PHOTO_H, f'{w["nat"]}')
            ok("주간 — 일간으로 넘어가지 않음", page.evaluate("() => window.NurungjiTest.debugState().view") == "week",
               page.evaluate("() => window.NurungjiTest.debugState().view"))
            page.screenshot(path=str(SHOT / "v133_week_lightbox.png"))
            close_lb()

            # ── 8. 사진 배치가 켜져 있으면 예전처럼 선택·이동 ───────────────
            print("\n[8] 사진 배치 중 — 예전 선택·이동 그대로")
            page.evaluate("() => window.NurungjiTest.setPhotoMode(true)")
            page.wait_for_timeout(300)
            page.evaluate("""() => { const el = document.querySelector('#wdPage .wd-ph');
                if (el) el.scrollIntoView({ block: 'center', inline: 'center' }); }""")
            page.wait_for_timeout(400)
            r0 = page.evaluate("""() => { const el = document.querySelector('#wdPage .wd-ph');
                const b = el.getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height }; }""")
            page.mouse.move(r0["x"] + r0["w"] / 2, r0["y"] + r0["h"] / 2)
            page.mouse.down(); page.mouse.up()
            page.wait_for_timeout(400)
            sel = page.evaluate("() => window.NurungjiTest.photoDebug().sel")
            ok("배치 중 — 누르면 선택만 되고 크게 보기는 열리지 않음", bool(sel) and not lb()["open"],
               f'선택 {bool(sel)} · 라이트박스 {lb()["open"]}')
            page.mouse.move(r0["x"] + r0["w"] / 2, r0["y"] + r0["h"] / 2)
            page.mouse.down()
            page.mouse.move(r0["x"] + r0["w"] / 2 + 26, r0["y"] + r0["h"] / 2 - 14, steps=6)
            page.mouse.up()
            page.wait_for_timeout(600)
            r1 = page.evaluate("""() => { const el = document.querySelector('#wdPage .wd-ph');
                const b = el.getBoundingClientRect(); return { x: b.x, y: b.y }; }""")
            ok("배치 중 — 선택한 사진은 끌어 옮겨짐", abs((r1["x"] - r0["x"]) - 26) < 3 and abs((r1["y"] - r0["y"]) + 14) < 3,
               f'가로 {r1["x"] - r0["x"]:.1f}px · 세로 {r1["y"] - r0["y"]:.1f}px · 시작 {r0["x"]:.0f},{r0["y"]:.0f}')
            ok("배치 중 — 크게 보기는 닫혀 있음", not lb()["open"])
            page.evaluate("() => window.NurungjiTest.setPhotoMode(false)")
            page.wait_for_timeout(300)

            # ── 9. ○월 메모 장 · 월별 메모 탭 ──────────────────────────────
            print("\n[9] ○월 메모 장 · 월별 메모 — 사진 톡하면 크게 보기")
            page.evaluate("() => window.NurungjiTest.goDiaryMemo(2026, 11)")
            page.wait_for_timeout(900)
            has_wms = page.evaluate("() => !!document.querySelector('#wmsStage .wms-item.wms-photo')")
            ok("○월 메모 장 — 사진이 보임", has_wms)
            if has_wms:
                page.evaluate("""() => { const el = document.querySelector('#wmsStage .wms-item.wms-photo');
                    el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); }""")
                page.wait_for_timeout(800)
                m = lb()
                ok("○월 메모 장 — 크게 보기 열림", m["open"] and m["cat"] == "diaryMemo", f'cat {m["cat"]}')
                ok("○월 메모 장 — 원본 해상도", m["nat"]["w"] == PHOTO_W, f'{m["nat"]}')
                page.screenshot(path=str(SHOT / "v133_diary_memo_lightbox.png"))
                close_lb()
            page.evaluate("() => window.NurungjiTest.goWeek('diary')")
            page.wait_for_timeout(400)
            page.evaluate("""() => { const b = document.querySelector('.tab[data-view="memo"]'); if (b) b.click(); }""")
            page.wait_for_timeout(900)
            # 사진을 심은 달(2026-11)로 맞춘다 — 오늘 날짜가 12월이면 처음엔 12월이 열린다
            page.evaluate("""() => { const b = document.querySelector('#memoMonths .memo-pill[data-month="11"]'); if (b) b.click(); }""")
            page.wait_for_timeout(900)
            has_mm = page.evaluate("() => !!document.querySelector('#memoCanvas .mm-item.mm-photo')")
            if has_mm:
                page.evaluate("""() => { const el = document.querySelector('#memoCanvas .mm-item.mm-photo');
                    el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); }""")
                page.wait_for_timeout(800)
                mm = lb()
                ok("월별 메모 — 사진 톡하면 크게 보기 열림", mm["open"] and mm["cat"] == "memo", f'cat {mm["cat"]}')
                ok("월별 메모 — 원본 해상도", mm["nat"]["w"] == PHOTO_W, f'{mm["nat"]}')
                page.screenshot(path=str(SHOT / "v133_memo_lightbox.png"))
                close_lb()
            else:
                ok("월별 메모 — 사진이 보임", False, "월별 메모 탭에 사진이 없습니다")

            # ── 10. 자르기 — 원본 픽셀 유지 ────────────────────────────────
            print("\n[10] 자르기 — 원본 픽셀 유지")
            page.evaluate("() => window.NurungjiTest.goDay('2026-11-30')")
            page.wait_for_timeout(800)
            pid = page.evaluate("""async () => { const d = await window.NurungjiTest.getDay('2026-11-30');
                return (d.photos || [])[0] && d.photos[0].id; }""")
            if pid:
                page.evaluate("(id) => window.NurungjiTest.openLightboxForTest([{ id }], 0, 'day')", pid)
                page.wait_for_timeout(700)
                page.click("#lbCrop")
                page.wait_for_timeout(700)
                page.click("#cropApply")
                page.wait_for_timeout(1600)
                meta3 = page.evaluate("(id) => window.NurungjiTest.photoMeta(id)", pid)
                ok("자르기 — 원본 해상도 그대로 (잘린 영역의 실제 픽셀)",
                   meta3 and meta3["w"] == PHOTO_W and meta3["h"] == PHOTO_H,
                   f'{meta3 and (meta3["w"], meta3["h"])}')
            else:
                ok("자르기 — 사진을 찾음", False)

            ok("콘솔 오류 없음", not errs, "; ".join(errs[:3]))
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
