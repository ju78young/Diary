#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🔍 v1.3.12 — 주간 종이 사진 화질 눈으로 확인 (사용자가 보낸 실제 문서 사진)

    python3 tools/preview_v1312_week_photo.py [사진경로]

기본 사진: /workspace/attachments/2026-12-04/17240-423954713ecb4cb4b9419d94e9129e4a.jpg
           (성과급 퇴직연금 적립 의사확인서 — 사용자가 "주간화면에서 사진이 깨져 보인다"며 보낸 문서)

찍는 것 (preview_run/ — 저장소에는 올리지 않는다. 개인 문서라서)
  preview_v1312_photo_before.png      예전 방식(목록용 썸네일 240px) 그대로 — 비교용
  preview_v1312_week_photo.png        지금 — 주간 날짜 칸 100%
  preview_v1312_week_photo_149.png    지금 — 149% 확대한 날짜 칸
  preview_v1312_week_photo_149_page.png 지금 — 149% 확대 화면 전체 (화면이 옆으로 밀리지 않는지)
선명도(라플라시안 분산)를 두 그림에서 재어 같이 찍는다.
"""
import base64
import functools
import http.server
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
PORT = 8933
DEFAULT_PHOTO = pathlib.Path("/workspace/attachments/2026-12-04/17240-423954713ecb4cb4b9419d94e9129e4a.jpg")

FIXED_DATE = r"""(() => {
  const OFFSET = new Date('2026-12-04T19:40:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""

SEED = r"""async (opt) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); });
    };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const toBlob = (b64, mime) => {
    const bin = atob(b64); const u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    return new Blob([u8], { type: mime });
  };
  // 공개용 — 브라우저에서 한글 문서를 직접 그린다 (개인 문서 대신, 글자가 또렷한지 보려고)
  const drawDoc = async (w, h) => {
    try { await document.fonts.load('16px BMJUA'); } catch (e) { /* 시스템 글꼴로 */ }
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);
    const F = px => `${px}px BMJUA, sans-serif`;
    g.fillStyle = '#ECEEE8'; g.fillRect(0, 0, w, h * 0.07);
    g.fillStyle = '#1E2825'; g.font = F(56); g.textBaseline = 'top';
    g.fillText('성과급 퇴직연금 적립 의사확인서', 44, 30);
    g.font = F(46); g.fillStyle = '#2A302E';
    const lines = [
      '1. 본인은 올해 성과급 중 일부를 퇴직연금 계좌에 추가 적립하는 것에 동의합니다.',
      '2. 적립 금액은 회사 급여 규정과 노사 합의로 정산된 금액으로 합니다.',
      '3. 적립 시기는 성과급 지급일로부터 14일 이내이며, 운용 지시는 따로 제출합니다.',
      '4. 본 확인서의 내용을 숙지하였고 이의가 없음을 확인합니다.',
      '5. 개인정보는 적립 업무 목적으로만 사용합니다.'
    ];
    let y = h * 0.14;
    for (const ln of lines) { g.fillText(ln, 44, y); y += 86; }
    y += 16;
    g.strokeStyle = '#9A9A9A'; g.lineWidth = 2;
    g.beginPath(); g.moveTo(40, y); g.lineTo(w - 40, y); g.stroke();
    y += 20;
    g.font = F(38); g.fillStyle = '#4A504E';
    for (let i = 0; i < 10; i++) {
      g.fillText(`  세부 산정 내역 ${i + 1}   금액·비율 확인란   ......................`, 40, y);
      y += 66;
    }
    g.fillStyle = '#141414'; g.font = F(44);
    g.fillText('2026. 12. 04.', w * 0.62, h - 150);
    g.fillText('신 청 인 : (서명)', w * 0.64, h - 110);
    return await new Promise(r => c.toBlob(r, 'image/jpeg', 0.94));
  };
  const blob = opt.b64 ? toBlob(opt.b64, 'image/jpeg') : await drawDoc(opt.w, opt.h);
  const thumb = await new Promise(res => {
    const url = URL.createObjectURL(blob); const img = new Image();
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
  // 사용자가 찍은 사진 — 칸 오른쪽에 크게 놓아 글자가 읽히는지 보기 좋게
  const pid = 'doc-17240';
  const date = opt.date || '2026-12-04';
  const rec = { id: pid, day: date, cat: 'day', blob, thumb, w: opt.w, h: opt.h, ts: Date.now() };
  const rows = [
    mk(date, {
      shift: 'morning', weather: 'cloud',
      memo: '성과급 퇴직연금 적립 의사확인서 제출.',
      schedules: [
        { id: 's1', time: '09:00', title: '오전 근무 · 장비 점검', done: true },
        { id: 's2', time: '14:00', title: '퇴직연금 서류 제출', done: true }
      ],
      meals: { lunch: '김치찌개', dinner: '집밥', breakfast: '', snack: '' },
      photos: [{ id: pid, w: opt.w, h: opt.h, ts: Date.now(),
                 ...(opt.layout ? { layout: opt.layout } : {}) }]
    })
  ];
  await new Promise(r => { const t = db.transaction(['days', 'photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    t.objectStore('photos').put(rec);
    t.oncomplete = r; });
  db.close();
  return true;
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def sharpness(path):
    """라플라시안 분산 — 값이 클수록 윤곽(글자 획)이 또렷하다."""
    from PIL import Image, ImageFilter, ImageStat
    im = Image.open(path).convert("L")
    lap = im.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
    st = ImageStat.Stat(lap)
    return round(st.var[0], 1)


def main():
    from playwright.sync_api import sync_playwright
    from PIL import Image

    # --phone: 사용자가 보낸 화면과 같은 조건(360×780 · 3배 · 사진은 기본 자리)으로 찍는다
    phone = "--phone" in sys.argv
    public = "--public" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if public:
        # 공개용 미리보기 — 개인 문서 대신 브라우저에서 그린 점검용 문서(가짜 이름·내용)를 쓴다
        out_dir = ROOT
        tag = ""
        w, h = 1000, 1600
        b64 = ""
        print(f"공개용 점검 문서 {w}×{h} (브라우저에서 그림)")
    else:
        target = pathlib.Path(args[0]) if args else DEFAULT_PHOTO
        out_dir = SHOT
        tag = "_real"
        if not target.exists():
            print(f"사진이 없습니다: {target}")
            return 1
        w, h = Image.open(target).size
        b64 = base64.b64encode(target.read_bytes()).decode()
        print(f"사진: {target.name} {w}×{h} · {target.stat().st_size / 1024:.0f}KB")

    SHOT.mkdir(exist_ok=True)
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(
                viewport={"width": 360, "height": 780} if phone else {"width": 412, "height": 915},
                device_scale_factor=3 if phone else 2, is_mobile=True, has_touch=True)
            page = ctx.new_page()
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            # 칸 폭의 46%를 차지하게 놓는다 (문서가 읽히는 크기)
            page.evaluate(SEED, {"b64": b64, "w": w, "h": h,
                                 "date": "2026-12-03" if phone else "2026-12-04",
                                 "layout": None if phone else {"x": 50, "y": 6, "w": 46, "u": "w"}})
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=15000)
            page.wait_for_timeout(400)
            page.evaluate("""() => { const b = document.querySelector('.tab[data-view="week"]'); if (b) b.click(); }""")
            page.wait_for_timeout(500)
            page.wait_for_function("""() => { const p = document.querySelector('#wdPage');
                return p && p.dataset.pq === 'screen'; }""", timeout=20000)
            page.wait_for_timeout(600)

            day = "2026-12-03" if phone else "2026-12-04"
            cell = page.locator(f'#wdPage .wd-day[data-date="{day}"]')
            print("사진 크기:", page.evaluate("""() => {
                const im = document.querySelector('#wdPage img[data-pid="doc-17240"]');
                const r = im.getBoundingClientRect();
                return { nw: im.naturalWidth, nh: im.naturalHeight, w: Math.round(r.width * 10) / 10,
                         h: Math.round(r.height * 10) / 10, q: im.dataset.q || '' }; }"""))

            # ① 지금 (원본 화질)
            cell.screenshot(path=str(out_dir / f"preview_v1312_week_photo{tag}.png"))
            page.locator('#wdPage img[data-pid="doc-17240"]').screenshot(
                path=str(SHOT / f"preview_v1312_photo_only{tag}.png"))
            # ② 예전 방식(썸네일 240px) — 같은 자리·같은 배율에서 비교용
            page.evaluate("""async () => {
                const im = document.querySelector('#wdPage img[data-pid="doc-17240"]');
                const u = await window.NurungjiTest.photoUrl('doc-17240', 'thumb');
                im.src = u; im.dataset.q = 'thumb';
            }""")
            page.wait_for_timeout(400)
            cell.screenshot(path=str(out_dir / f"preview_v1312_photo_before{tag}.png"))
            page.locator('#wdPage img[data-pid="doc-17240"]').screenshot(
                path=str(SHOT / f"preview_v1312_photo_before_only{tag}.png"))
            # 다시 원본으로
            page.evaluate("""async () => {
                const im = document.querySelector('#wdPage img[data-pid="doc-17240"]');
                im.src = await window.NurungjiTest.photoUrl('doc-17240', 'screen'); im.dataset.q = 'screen';
            }""")
            page.wait_for_timeout(500)

            # ③ 149% — 사용자가 보던 배율 (손가락으로 확대한 중간값)
            page.evaluate("""() => { const el = document.querySelector('#wdScroll');
                el.scrollLeft = 0; el.scrollTop = 0; window.NurungjiTest.weekZoomTo(1.49); }""")
            page.wait_for_timeout(700)
            print("배율:", page.evaluate("() => window.NurungjiTest.weekDebug().zoom"),
                  "· scrollLeft:", page.evaluate("() => document.querySelector('#wdScroll').scrollLeft"))
            if phone:
                cell.scroll_into_view_if_needed()
                page.wait_for_timeout(500)
                page.screenshot(path=str(SHOT / "preview_v1312_phone_149_real.png"))
                page.locator('#wdPage img[data-pid="doc-17240"]').screenshot(
                    path=str(SHOT / "preview_v1312_photo_149_only_real.png"))
                # 같은 화면·같은 149% 에서 예전(썸네일 240px)은 어떻게 보였는지
                page.evaluate("""async () => {
                    const im = document.querySelector('#wdPage img[data-pid="doc-17240"]');
                    im.src = await window.NurungjiTest.photoUrl('doc-17240', 'thumb'); im.dataset.q = 'thumb';
                }""")
                page.wait_for_timeout(500)
                page.screenshot(path=str(SHOT / "preview_v1312_phone_149_before_real.png"))
                page.locator('#wdPage img[data-pid="doc-17240"]').screenshot(
                    path=str(SHOT / "preview_v1312_photo_149_before_only_real.png"))
                page.evaluate("""async () => {
                    const im = document.querySelector('#wdPage img[data-pid="doc-17240"]');
                    im.src = await window.NurungjiTest.photoUrl('doc-17240', 'screen'); im.dataset.q = 'screen';
                }""")
            cell.screenshot(path=str(out_dir / f"preview_v1312_week_photo_149{tag}.png"))
            page.screenshot(path=str(SHOT / f"preview_v1312_week_photo_149_page{tag}.png"))
            # 사진만 크게 — 글자 획을 눈으로 보려고
            page.locator('#wdPage img[data-pid="doc-17240"]').screenshot(
                path=str(SHOT / f"preview_v1312_photo_149_only{tag}.png"))

            # ④ 240%까지 — 가장 크게 확대해도 원본 픽셀이 남는지
            page.evaluate("""() => { window.NurungjiTest.weekZoomTo(2.4); }""")
            page.wait_for_timeout(700)
            cell.screenshot(path=str(SHOT / f"preview_v1312_week_photo_240{tag}.png"))
            page.locator('#wdPage img[data-pid="doc-17240"]').screenshot(
                path=str(SHOT / f"preview_v1312_photo_240_only{tag}.png"))

            browser.close()
    finally:
        httpd.shutdown()

    for name in (f"preview_v1312_photo_before{tag}.png", f"preview_v1312_week_photo{tag}.png",
                 f"preview_v1312_week_photo_149{tag}.png"):
        p = out_dir / name
        if not p.exists():
            p = SHOT / name
        q = sharpness(p)
        print(f"  {name}  선명도(라플라시안 분산) {q}")
    # 같은 사진만 잘라 견준다 (칸 전체에는 줄·글자가 섞여 차이가 묻힌다)
    for name in (f"preview_v1312_photo_before_only{tag}.png", f"preview_v1312_photo_only{tag}.png",
                 f"preview_v1312_photo_149_only{tag}.png"):
        p = SHOT / name
        if p.exists():
            print(f"  {name}  선명도(라플라시안 분산) {sharpness(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
