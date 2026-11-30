#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📷 v1.3.3 원본 화질 비교 미리보기

    python3 tools/preview_v133_compare.py

만드는 그림
  preview_v133_quality.png   — 같은 캡처를 ① 예전(1080px·JPEG 0.78) ② 새 규격(원본 그대로)로 담았을 때
                                글자가 읽히는지 나란히 비교 (같은 영역을 같은 크기로 확대)
  preview_v133_lightbox.png  — 앱에서 사진을 눌러 크게 본 모습(1:1 확대해 글자를 읽는 장면)
  preview_v133_week.png      — 주간 종이 다이어리에 사진을 붙여 둔 모습
"""
import functools
import http.server
import os
import pathlib
import socketserver
import threading

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run"
TMP = SHOT / "tmp"
PORT = 8897

W, H = 1440, 3088
LINES = ["2026년 11월 관리비 고지서", "전기 42,300 · 수도 18,900 · 난방 96,200",
         "납기일 2026-12-15  (자동이체)", "관리비 187,400원 · 장기수선 12,000원"]
FONT = None
for cand in [str(WWW / "fonts" / "BMJUA_ttf.ttf"),
             "/workspace/work/fonts/NotoSansKR-Regular.otf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
    if pathlib.Path(cand).exists():
        FONT = cand
        break


def make_capture(path):
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 170], fill=(18, 58, 107))
    f_big = ImageFont.truetype(FONT, 40) if FONT else None
    f = ImageFont.truetype(FONT, 16) if FONT else None
    d.text((44, 56), "11월 관리비 고지서", fill=(255, 255, 255), font=f_big)
    y = 250
    for line in LINES:
        d.text((60, y), line, fill=(20, 20, 20), font=f)
        d.line([(60, y + 30), (W - 60, y + 30)], fill=(205, 205, 205), width=2)
        y += 72
    for i in range(26):
        d.text((60, 600 + i * 90), f"항목 {i + 1:02d}          사용량 {i * 3 + 7}.{i} ㎥          12,{i}00원",
               fill=(70, 70, 70), font=f)
        d.line([(60, 630 + i * 90), (W - 60, 630 + i * 90)], fill=(215, 215, 215), width=1)
    im.save(path, "JPEG", quality=95)
    return path


def old_version(src, dst):
    """v1.3.2 까지의 일간 사진 규격 — 긴 변 1080px · JPEG 0.78"""
    im = Image.open(src)
    k = 1080 / max(im.size)
    im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    im.save(dst, "JPEG", quality=78)
    return dst


def crop_region(path, box, size):
    im = Image.open(path)
    c = im.crop(box)
    return c.resize((size[0], size[1]), Image.LANCZOS)


def compose_compare(new_path, old_path, out):
    """같은 글자 영역을 같은 크기로 키워 나란히 — 왼쪽 예전, 오른쪽 새 규격"""
    # 글자 영역(원본 좌표) — 위쪽 4줄
    box_new = (52, 236, 1000, 560)
    k = 1080 / max(W, H)
    box_old = tuple(int(v * k) for v in box_new)
    panel_w = 660
    panel_h = int(panel_w * (box_new[3] - box_new[1]) / (box_new[2] - box_new[0]))
    left = crop_region(old_path, box_old, (panel_w, panel_h))
    right = crop_region(new_path, box_new, (panel_w, panel_h))

    pad, head, foot = 26, 74, 46
    canvas = Image.new("RGB", (pad * 3 + panel_w * 2, head + panel_h + foot + pad * 2), (251, 246, 236))
    canvas.paste(left, (pad, head))
    canvas.paste(right, (pad * 2 + panel_w, head))
    d = ImageDraw.Draw(canvas)
    fb = ImageFont.truetype(FONT, 30) if FONT else None
    fs = ImageFont.truetype(FONT, 21) if FONT else None
    d.text((pad, 22), "v1.3.2 까지 — 긴 변 1080px · JPEG 0.78", fill=(150, 60, 40), font=fb)
    d.text((pad * 2 + panel_w, 22), "v1.3.3 — 원본 화질 그대로", fill=(38, 90, 80), font=fb)
    d.text((pad, head + panel_h + 12),
           "같은 캡처를 같은 크기로 키운 화면입니다. 왼쪽은 1080px 로 줄이며 글자가 뭉개지고, 오른쪽은 원본이라 그대로 읽힙니다.",
           fill=(90, 80, 66), font=fs)
    canvas.save(out)


SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); }); };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const blob = await (await fetch(opt.url)).blob();
  const day = { date: '2026-11-30', weather: 'sunny', temp: '최저 4° / 최고 16°', shift: 'vacation', mood: 'calm',
    memo: '11월 관리비 자동이체 확인', schedules: [{ id:'s1', time:'09:00', title:'관리비 자동이체 확인', done:true }],
    photos: [{ id: 'pcap', w: opt.w, h: opt.h, ts: Date.now() }],
    meals: { breakfast:'', lunch:'추어탕', dinner:'', snack:'' },
    meds: { done:false, time:'', note:'', morning:false, lunch:false, evening:false },
    shopping: [], account: { amount:'', profit:'', pension:'', isa:'', note:'', photos:[], index:null },
    evCharge: '', updatedAt: Date.now() };
  await new Promise(r => { const t = db.transaction(['days','photos'], 'readwrite');
    t.objectStore('days').put(day);
    t.objectStore('photos').put({ id: 'pcap', day: '2026-11-30', cat: 'day', blob, thumb: blob, w: opt.w, h: opt.h, ts: Date.now() });
    t.oncomplete = r; });
  db.close(); return true;
}"""


def app_shots(capture_path):
    from playwright.sync_api import sync_playwright
    import base64
    data = "data:image/jpeg;base64," + base64.b64encode(capture_path.read_bytes()).decode()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 412, "height": 915}, device_scale_factor=2)
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            pg.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            pg.evaluate(SEED, {"url": data, "w": W, "h": H})
            pg.reload(wait_until="load")
            pg.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(SHOT / "preview_v133_week.png"))

            # 사진을 톡 → 크게 보기 → 1:1 → 글자가 있는 위쪽으로 끌기
            pg.evaluate("""() => { const el = document.querySelector('#wdPage .wd-ph');
                el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); }""")
            pg.wait_for_timeout(1000)
            pg.click("#lbZoomOne")
            pg.wait_for_timeout(400)
            # 글자가 있는 위쪽으로 — 1:1 배율에서 맨 위까지 올린다
            print("  ", pg.evaluate("() => window.NurungjiTest.lbSet(window.NurungjiTest.lightboxDebug().one, 0, 9999)"))
            pg.wait_for_timeout(900)
            # 창 전체를 한 장으로 (요소 캡처 — 변형(transform)한 사진이 화면 그대로 찍힌다)
            pg.locator("#lightbox").screenshot(path=str(SHOT / "preview_v133_lightbox.png"))
            # 글자 부분만 잘라 크게 — 눈으로 읽히는지 보이게
            from PIL import Image as _I
            im = _I.open(SHOT / "preview_v133_lightbox.png")
            im.crop((0, 0, im.width, 760)).save(SHOT / "preview_v133_lightbox_zoom.png")
            b.close()
    finally:
        httpd.shutdown()


def main():
    SHOT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    new = make_capture(TMP / "capture_new.jpg")
    old = old_version(new, TMP / "capture_old1080.jpg")
    compose_compare(new, old, SHOT / "preview_v133_quality.png")
    print("· preview_v133_quality.png 저장")
    app_shots(new)
    print("· preview_v133_lightbox.png · preview_v133_week.png 저장")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
