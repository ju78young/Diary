#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📷 v1.3.2 비교 미리보기 — 같은 사진을 세로 화면 / 가로 화면에서

    python3 tools/preview_v132_compare.py

만드는 것 (preview_run/)
  · v132_세로_칸.png        — 세로 폰 화면, 11.30 칸 (사진 배치 그대로)
  · v132_가로_칸.png        — 가로로 돌린 뒤 같은 칸
  · v132_비교.png           — 두 칸을 나란히 붙이고 설명을 넣은 그림
  · v132_세로_전체.png · v132_가로_전체.png — 화면 전체
"""
import functools
import http.server
import json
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
PORT = 8895
FONTS = ["/workspace/work/fonts/NotoSansCJKkr-Bold.otf",
         "/workspace/work/fonts/NotoSansCJKkr-Medium.otf"]

SEED = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  // 본선 진출자 명단 표를 닮은 세로 문서 사진 (1080 × 1440)
  const W = 1080, H = 1440;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d');
  g.fillStyle = '#fff'; g.fillRect(0, 0, W, H);
  g.fillStyle = '#1d3557'; g.fillRect(0, 0, W, 120);
  g.fillStyle = '#fff'; g.font = 'bold 46px sans-serif'; g.textAlign = 'center';
  g.fillText('본선 진출자 명단', W / 2, 78);
  g.textAlign = 'left'; g.font = '22px sans-serif';
  const cols = [0, 90, 200, 400, 640, 820, 960, 1080];
  g.strokeStyle = '#8fa8c8'; g.lineWidth = 2;
  g.fillStyle = '#eef3fa'; g.fillRect(0, 120, W, 56);
  g.fillStyle = '#22313f'; g.font = 'bold 22px sans-serif';
  ['순번', '구분', '성명', '부서', '과제명', '직급'].forEach((t, i) => {
    if (i < cols.length - 1) g.fillText(t, cols[i] + 12, 158);
  });
  g.font = '21px sans-serif';
  const names = ['김○○', '이○○', '박○○', '최○○', '정○○', '강○○', '조○○', '윤○○', '장○○', '임○○', '한○○', '오○○'];
  for (let i = 0; i < 12; i++) {
    const y = 176 + i * 92;
    g.fillStyle = i % 2 ? '#fbfcfe' : '#fff'; g.fillRect(0, y, W, 92);
    g.strokeStyle = '#c9d6e6'; g.strokeRect(0, y, W, 92);
    cols.slice(0, 6).forEach((x, ci) => {
      g.strokeStyle = '#c9d6e6'; g.beginPath(); g.moveTo(cols[ci + 1], y); g.lineTo(cols[ci + 1], y + 92); g.stroke();
    });
    g.fillStyle = '#22313f';
    [String(i + 1), '기술', names[i], '기술국', 'AI 활용 과제 보고', '부장'].forEach((t, ci) => {
      g.fillText(t, cols[ci] + 12, y + 56);
    });
  }
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.92));
  const tc = document.createElement('canvas'); tc.width = 216; tc.height = 288;
  tc.getContext('2d').drawImage(c, 0, 0, 216, 288);
  const tBlob = await new Promise(r => tc.toBlob(r, 'image/jpeg', 0.75));
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [], meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const rows = [
    mk('2026-11-30', { weather: 'sunny', temp: '최저 4° / 최고 16°', shift: 'vacation', mood: 'smile',
      schedules: [
        { id: 'a1', time: '15:40', title: '✈️ 제주항공 7C509 (김해→제주)', done: false },
        { id: 'a2', time: '17:00', title: '🚗 퍼시픽렌트카 픽업 (셀토스 2026)', done: false },
        { id: 'a3', time: '18:30', title: '🏡 에어비앤비 체크인', done: false },
        { id: 'a4', time: '19:15', title: '🐟 1일차 저녁: 고등어횟집', done: false },
        { id: 'a5', time: '', title: '점심 추어탕', done: false },
        { id: 'a6', time: '', title: 'AI활용경진대회 결과보고서 제출완료', done: false },
        { id: 'a7', time: '', title: '본선진출자에게 AI 구독비 지원방법 공유', done: false }],
      photos: [{ id: 'pdemo', w: W, h: H, ts: Date.now(), layout: { x: 56, y: 17.4, w: 36, h: 48, u: 'w' } }],
      account: { amount: '7000', profit: '', pension: '', isa: '', note: '', photos: [], index: null } }),
    mk('2026-11-29', { memo: '제주 여행 전날 밤 짐 싸기.' }),
    mk('2026-12-01', { memo: '제주 둘째 날' }),
    mk('2026-12-02', { memo: '둘째날' })
  ];
  await new Promise(r => { const t = db.transaction(['days','photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    t.objectStore('photos').put({ id: 'pdemo', day: '2026-11-30', cat: 'day', blob, thumb: tBlob,
      w: W, h: H, ts: Date.now() });
    t.oncomplete = r; });
  db.close(); return true;
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def font(idx, size):
    try:
        return ImageFont.truetype(FONTS[idx], size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def compose(dst, items, title, lines):
    """items: [(png, label)] · lines: 설명 줄들 — 두 칸을 나란히 붙이고 위에 설명을 넣는다."""
    imgs = [Image.open(p) for p, _ in items]
    pad, head = 26, 178
    body_w = sum(i.width for i in imgs) + pad * (len(imgs) + 1)
    f_title, f_sub, f_lab = font(0, 34), font(1, 21), font(0, 23)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    widths = [probe.textlength(title, font=f_title)] + [probe.textlength(l, font=f_sub) for l in lines]
    w = int(max(body_w, max(widths) * 1.04) + pad * 2)
    h = max(i.height for i in imgs) + head + pad * 2 + 34
    canvas = Image.new("RGB", (w, h), (251, 247, 238))
    d = ImageDraw.Draw(canvas)
    d.text((pad, 20), title, font=f_title, fill=(46, 56, 53))
    y = 68
    for line in lines:
        d.text((pad, y), line, font=f_sub, fill=(122, 110, 88))
        y += 28
    x = pad
    for im, (_, label) in zip(imgs, items):
        d.text((x, head - 38), label, font=f_lab, fill=(142, 78, 47))
        canvas.paste(im, (x, head))
        d.rectangle([x - 1, head - 1, x + im.width, head + im.height], outline=(216, 203, 178), width=2)
        x += im.width + pad
    canvas.save(dst)
    print("  ·", dst)


def main():
    from playwright.sync_api import sync_playwright
    SHOT.mkdir(exist_ok=True)
    httpd = serve()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2,
                                is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.evaluate(SEED)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.evaluate("""() => { const t=document.querySelector('.tab[data-view="week"]'); if(t) t.click(); }""")
            page.wait_for_timeout(800)

            def cell_shot(path):
                el = page.query_selector('#wdPage .wd-day[data-date="2026-11-30"]')
                el.scroll_into_view_if_needed()
                page.wait_for_timeout(200)
                el.screenshot(path=path)

            def photo_box():
                return page.evaluate("""() => {
                  const el = document.querySelector('#wdPage .wd-ph.ph-free');
                  const img = el.querySelector('img');
                  const b = el.getBoundingClientRect();
                  return { w: Math.round(b.width), h: Math.round(b.height),
                           ar: +(b.width / b.height).toFixed(3),
                           nat: +(img.naturalWidth / img.naturalHeight).toFixed(3) };
                }""")

            cell_shot(str(SHOT / "v132_세로_칸.png"))
            box_p = photo_box()
            page.screenshot(path=str(SHOT / "v132_세로_전체.png"))
            page.set_viewport_size({"width": 915, "height": 412})
            page.wait_for_timeout(1000)
            cell_shot(str(SHOT / "v132_가로_칸.png"))
            box_l = photo_box()
            print("  세로 사진 상자", box_p, "· 가로", box_l)
            page.screenshot(path=str(SHOT / "v132_가로_전체.png"))
            b.close()
    finally:
        httpd.shutdown()

    compose(SHOT / "v132_비교.png",
            [(SHOT / "v132_세로_칸.png", "세로 화면 100%"),
             (SHOT / "v132_가로_칸.png", "가로 화면 (회전)")],
            "v1.3.2 — 같은 사진, 세로 / 가로",
            ["사진 상자 {0}×{1}px (비율 {2})  →  가로에서 {3}×{4}px (비율 {5}) · 원본 비율 {6}".format(
                box_p["w"], box_p["h"], box_p["ar"], box_l["w"], box_l["h"], box_l["ar"], box_p["nat"]),
             "사진 자리를 모두 ‘칸 폭’ 기준으로 바꿔 회전해도 늘어나지 않고 같은 자리에 머뭅니다 · 머리줄 기온은 날씨 아이콘만"])


if __name__ == "__main__":
    main()
