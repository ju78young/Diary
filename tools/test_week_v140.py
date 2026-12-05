#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📓 v1.4.0 점검 — 주간 종이 읽기 폭 · 겹침/잘림 · MEMO 칸 · 사진 다른 날짜로 (Playwright)

    python3 tools/test_week_v140.py

사용자가 보낸 화면(2026-11-29 ~ 12-05 주)과 같은 조건을 심고 확인한다.
  A. 종이 폭 — 폰 세로 화면에서도 4열이 찌그러져 들어가지 않고 900px 폭 그대로,
     좌우로 밀어 보며, － 로 70%·50% 까지 줄일 수 있다
  B. 겹침·잘림 — 본문이 아무리 길어도 하단 3칸 계좌 카드와 겹치지 않고,
     계좌 카드 숫자·‘○월 합계’ 배지가 잘리지 않는다
  C. 근무현황 — 주간 화면·PDF 모두 4글자(오전근무·휴일근무·오후반차)까지 보인다
  D. MEMO 칸 — 칸을 눌러 바로 글을 쓰면 그 주 일요일 기록에 저장되고, 다시 열어도 남고 PDF에도 찍힌다
     ＋ 사진으로 사진을 붙이고, 🖼️ 사진 배치에서 끌어 자리를 옮기면 그 자리로 저장된다
  E. 사진 다른 날짜로 — 일간 사진·계좌 캡처를 다른 날짜로 이동/복사하고 원본 기록(day)도 따라간다
"""
import functools
import http.server
import io
import json
import os
import pathlib
import socketserver
import threading

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
SHOT = ROOT / "preview_run"
PORT = 8951

WEEK_SUN = "2026-11-29"

FIXED_DATE = r"""(() => {
  const OFFSET = new Date('2026-12-05T10:20:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""

SEED = r"""async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary', 3);
    q.onupgradeneeded = () => { const d = q.result;
      [['days','date'],['photos','id'],['memos','month'],['months','month']].forEach(([n, k]) => {
        if (!d.objectStoreNames.contains(n)) d.createObjectStore(n, { keyPath: k }); }); };
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); });
  const mk = (date, s) => Object.assign({ date, weather: null, temp: '', shift: null, mood: '', moods: [],
    memo: '', schedules: [], photos: [],
    meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now() }, s || {});
  const sch = (t, title, done) => ({ id: 's' + t + title, time: t, title, done: !!done });
  const kospi = { value: '5,273.12', diff: '-12.34', pct: '-0.23', at: Date.now() };
  // 문서 사진 한 장 (12.03) — 다른 날짜로 옮기기·복사하기 점검용
  const c = document.createElement('canvas'); c.width = 900; c.height = 1200;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, 900, 1200);
  g.fillStyle = '#222'; g.font = '40px sans-serif';
  for (let i = 0; i < 12; i++) g.fillText('검사용 문서 ' + (i + 1) + ' 줄', 40, 90 + i * 80);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.9));
  const thumb = await new Promise(res => {
    const url = URL.createObjectURL(blob); const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 240 / Math.max(img.naturalWidth, img.naturalHeight));
      const cc = document.createElement('canvas');
      cc.width = Math.round(img.naturalWidth * k); cc.height = Math.round(img.naturalHeight * k);
      cc.getContext('2d').drawImage(img, 0, 0, cc.width, cc.height);
      URL.revokeObjectURL(url); cc.toBlob(b => res(b), 'image/jpeg', 0.7);
    };
    img.src = url; });
  const pid = 'p-doc-1203';
  const rows = [
    mk('2026-11-29', {
      shift: 'off', weather: 'sunny', moods: ['good'], meds: { done: true, time: '07:00', note: '' }, evCharge: '7000',
      memo: '휴가 대비 · AI경진대회 마감 문서 작성 · 산책 2번',
      schedules: [sch('15:40', '제주공항 도착'), sch('17:00', '렌터카 픽업'), sch('18:30', '숙소 체크인'), sch('19:15', '저녁 식사')],
      meals: { lunch: '공항 국수', dinner: '흑돼지', breakfast: '', snack: '' }
    }),
    mk('2026-11-30', {
      shift: 'vacation', weather: 'cloud', moods: ['steamy'], meds: { done: true, time: '08:00', note: '' },
      memo: '휴가 대비 제주여행 준비 · 예약 확인 · 짐 싸기 · 렌터카 서류 준비 · 비상약 챙기기\n부모님 선물 구입 · 동생 선물 구입 · 책 두 권 챙기기 · 우산 챙기기 · 보조배터리 충전',
      schedules: [
        sch('09:00', '아침 식사 · 숙소 조식'), sch('10:30', '협재 해변 산책'), sch('12:00', '점심 · 고기국수'),
        sch('14:00', '카멜리아 힐 관람'), sch('16:30', '오설록 티뮤지엄'), sch('18:00', '저녁 · 흑돼지'),
        sch('20:00', '숙소 복귀 · 짐 정리'), sch('21:30', '내일 일정 확인'), sch('22:30', '사진 정리')
      ],
      meals: { lunch: '고기국수', dinner: '흑돼지', breakfast: '', snack: '' },
      account: { amount: '324000000', profit: '', pension: '322000000', isa: '90500000', note: '', photos: [], index: { kospi } },
      evCharge: '2400'
    }),
    mk('2026-12-01', {
      shift: 'vacation', weather: 'sunny', moods: ['drive'],
      schedules: [sch('09:00', '플러스 렌터카 반납 · 공항 이동'), sch('09:20', '아침 · 공항 식당'),
                 sch('09:30', '카페 · 커피 한잔 · 기념품'), sch('17:15', '서귀포 올레시장'), sch('18:00', '저녁 · 해산물')],
      meals: { lunch: '해물뚝배기', dinner: '회', breakfast: '', snack: '' },
      memo: '협재 2건 도착 (SSD, 린빨) · 렌터카 반납 · 택배 확인',
      account: { amount: '', profit: '', pension: '323500000', isa: '90800000', note: '', photos: [], index: { kospi } }
    }),
    mk('2026-12-02', { shift: 'vacation', weather: 'cloud',
      schedules: [sch('09:30', '숙소 정리 · 체크아웃'), sch('10:15', '산책 · 카페'), sch('10:40', '제주공항 이동'),
                 sch('11:25', '용품 구입'), sch('11:50', '피시방 · 대기'), sch('12:10', '아버지 · 김해 도착')] }),
    mk('2026-12-03', { shift: 'morning', weather: 'cloud',
      schedules: [sch('08:00', '오전근무조 · 장비 점검'), sch('10:00', '점심 · 봉급 · 탕수육')],
      memo: 'AI 분석 탈락 · 참가자들 · 힘내시몬 · 균정님',
      photos: [{ id: pid, w: 900, h: 1200, ts: Date.now() }] }),
    mk('2026-12-04', { shift: 'morning', weather: 'rain', evCharge: '14431',
      schedules: [sch('09:00', '점심 급배근무 · 고경련부장님 · 랑 옥동 신사옥 · 구정 및 국장')] }),
    mk('2026-12-05', { shift: 'off', weather: 'rain', moods: ['tired'],
      schedules: [sch('10:00', '고구마푸딩'), sch('11:00', '사용하리 (트레이더스)'), sch('12:00', '혜원이 · 약속남감')] })
  ];
  await new Promise(r => { const t = db.transaction(['days', 'photos'], 'readwrite');
    rows.forEach(d => t.objectStore('days').put(d));
    t.objectStore('photos').put({ id: pid, day: '2026-12-03', cat: 'day', blob, thumb, w: 900, h: 1200, ts: Date.now() });
    t.oncomplete = r; });
  db.close();
  return true;
}"""

MEASURE = r"""() => {
  const page = document.querySelector('#wdPage');
  const scroll = document.querySelector('#wdScroll');
  const pr = page.getBoundingClientRect();
  const out = {
    label: (document.querySelector('#wzLabel') || {}).textContent || '',
    paperW: Math.round(pr.width * 10) / 10, paperH: Math.round(pr.height * 10) / 10,
    scrollW: scroll.scrollWidth, clientW: scroll.clientWidth,
    innerW: window.innerWidth, cells: [], acc: [], badges: [], shifts: []
  };
  document.querySelectorAll('#wdPage .wd-day').forEach(cell => {
    const inner = cell.querySelector('.wd-dinner');
    const acc = cell.querySelector('.accq');
    const ir = inner ? inner.getBoundingClientRect() : null;
    const ar = acc ? acc.getBoundingClientRect() : null;
    const cr = cell.getBoundingClientRect();
    let lineOver = 0;
    if (ir && ar) {
      cell.querySelectorAll('.wd-line, .wd-meal, .wd-memo, .wd-note').forEach(el => {
        const r = el.getBoundingClientRect();
        if (r.bottom > ar.top + 0.5 && r.height > 0) lineOver++;
      });
    }
    out.cells.push({
      date: cell.dataset.date, cellW: Math.round(cr.width * 10) / 10,
      innerBottom: ir ? Math.round(ir.bottom * 10) / 10 : null,
      accTop: ar ? Math.round(ar.top * 10) / 10 : null,
      overlap: !!(ir && ar && ir.bottom > ar.top + 0.5),
      lineOver: lineOver,
      innerScroll: inner ? inner.scrollHeight : 0, innerClient: inner ? inner.clientHeight : 0
    });
    cell.querySelectorAll('.accq-c').forEach(c => {
      const v = c.querySelector('.accq-v'), s = c.querySelector('.accq-s'), k = c.querySelector('.accq-k');
      out.acc.push({
        date: cell.dataset.date, v: v ? v.textContent : '', s: s ? s.textContent : '', k: k ? k.textContent : '',
        vClip: v ? Math.round((v.scrollWidth - v.clientWidth) * 10) / 10 : 0,
        sClip: s ? Math.round((s.scrollWidth - s.clientWidth) * 10) / 10 : 0,
        kClip: k ? Math.round((k.scrollWidth - k.clientWidth) * 10) / 10 : 0
      });
    });
    cell.querySelectorAll('.wd-ev').forEach(el => {
      const r = el.getBoundingClientRect();
      out.badges.push({ date: cell.dataset.date, text: el.textContent,
        dx: Math.round((r.right - (cr.right - 1)) * 10) / 10, w: Math.round(r.width * 10) / 10,
        clip: el.scrollWidth - el.clientWidth });
    });
    cell.querySelectorAll('.wd-sh').forEach(el => {
      out.shifts.push({ date: cell.dataset.date, text: el.textContent,
        clip: el.scrollWidth - el.clientWidth, h: Math.round(el.getBoundingClientRect().height * 10) / 10 });
    });
  });
  return out;
}"""

MEMO_MEASURE = r"""() => {
  const cell = document.querySelector('#wdPage .wd-wm');
  if (!cell) return { found: false };
  const ta = cell.querySelector('.wd-wm-input');
  const body = cell.querySelector('.wd-wm-body');
  const cr = cell.getBoundingClientRect(), br = body.getBoundingClientRect();
  const imgs = Array.from(cell.querySelectorAll('img[data-pid]')).map(im => ({
    pid: im.dataset.pid, date: im.dataset.date, free: !!im.closest('.ph-free'),
    w: Math.round(im.getBoundingClientRect().width), h: Math.round(im.getBoundingClientRect().height)
  }));
  return {
    found: true, value: ta ? ta.value : null, focused: ta ? document.activeElement === ta : null,
    cellW: Math.round(cr.width * 10) / 10, bodyW: Math.round(br.width * 10) / 10,
    bodyH: Math.round(br.height * 10) / 10, imgs: imgs,
    addBtn: !!cell.querySelector('.wd-wm-add')
  };
}"""


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def jpeg_bytes(w=800, h=1000, label="주간 메모 사진"):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, 80], fill=(236, 238, 232))
    d.text((24, 30), label, fill=(30, 40, 38))
    for i in range(8):
        d.line([(30, 140 + i * 90), (w - 30, 140 + i * 90)], fill=(180, 175, 165), width=2)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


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
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(900)

            print("\nA. 종이 폭 — 폰 세로에서도 4열이 찌그러지지 않고, 옆으로 밀어 본다")
            m = page.evaluate(MEASURE)
            c.ok(abs(m["paperW"] - 900) <= 6, "종이 폭 900px (100% 기본)", f"paperW={m['paperW']}")
            c.ok(m["scrollW"] > m["clientW"] + 300, "화면보다 넓어 좌우로 밀어 본다",
                 f"scrollW={m['scrollW']} clientW={m['clientW']}")
            c.ok(m["label"] == "100%", "배율 표시 100%", m["label"])
            cell_ws = [x["cellW"] for x in m["cells"]]
            c.ok(cell_ws and min(cell_ws) >= 200, "날짜 칸 폭 200px 이상", str(sorted(cell_ws)[:3]))
            z7 = page.evaluate("() => NurungjiTest.weekZoomTo(0.7)")
            page.wait_for_timeout(200)
            m7 = page.evaluate(MEASURE)
            c.ok(abs(m7["paperW"] - 630) <= 8 and m7["label"] == "70%", "－ 로 70% 까지 줄인다",
                 f"{m7['paperW']}px {m7['label']}")
            z5 = page.evaluate("() => NurungjiTest.weekZoomTo(0.5)")
            page.wait_for_timeout(200)
            m5 = page.evaluate(MEASURE)
            c.ok(abs(m5["paperW"] - 450) <= 8 and m5["label"] == "50%", "－ 로 50% 까지 줄인다",
                 f"{m5['paperW']}px {m5['label']}")
            page.evaluate("() => NurungjiTest.weekZoomTo(1)")
            page.wait_for_timeout(300)

            print("\nB. 겹침·잘림 — 긴 본문도 계좌 카드와 겹치지 않고 숫자·배지가 잘리지 않는다")
            m = page.evaluate(MEASURE)
            long_cell = [x for x in m["cells"] if x["date"] == "2026-11-30"][0]
            c.ok(long_cell["accTop"] is not None, "11.30 칸에 3칸 계좌 카드가 있다")
            c.ok(not long_cell["overlap"], "11.30 본문과 계좌 카드가 겹치지 않는다",
                 f"innerBottom={long_cell['innerBottom']} accTop={long_cell['accTop']}")
            c.ok(long_cell["lineOver"] == 0, "11.30 본문 줄이 계좌 카드 위로 흘러나오지 않는다",
                 f"넘친 줄 {long_cell['lineOver']}개")
            c.ok(all(not x["overlap"] for x in m["cells"]), "모든 날짜 칸: 본문·계좌 카드 분리")
            clips = [a for a in m["acc"] if a["vClip"] > 0.6 or a["sClip"] > 0.6 or a["kClip"] > 0.6]
            c.ok(len(clips) == 0, "계좌 카드 숫자·등락·이름이 잘리지 않는다",
                 json.dumps(clips[:3], ensure_ascii=False))
            full = [a for a in m["acc"] if a["date"] == "2026-11-30" and a["v"].startswith("322")]
            c.ok(full and "322,000,000" in full[0]["v"], "322,000,000 이 온전히 보인다",
                 full[0]["v"] if full else "없음")
            bad = [b for b in m["badges"] if b["dx"] > -0.5 or b["clip"] > 0.6]
            c.ok(len(bad) == 0 and any("11월 합계" in b["text"] for b in m["badges"]),
                 "‘11월 합계’ 배지가 오른쪽에서 잘리지 않는다", json.dumps(bad, ensure_ascii=False))

            print("\nC. 근무현황 — 주간 화면·PDF 모두 4글자까지")
            texts = {s["date"]: s for s in m["shifts"]}
            c.ok(texts.get("2026-12-03", {}).get("text") == "오전근무", "12.03 오전근무 (4글자)",
                 texts.get("2026-12-03", {}).get("text", ""))
            c.ok(all(s["clip"] <= 0.6 for s in m["shifts"]), "근무현황 배지가 잘리지 않는다",
                 json.dumps([s for s in m["shifts"] if s["clip"] > 0.6], ensure_ascii=False))
            pdf_shifts = page.evaluate("""async () => {
                await NurungjiTest.buildWeekPrintHere();
                return Array.from(document.querySelectorAll('#yearPrint .yw-sh')).map(e => e.textContent);
            }""")
            c.ok("오전근무" in pdf_shifts, "PDF 근무현황도 오전근무 (4글자)", json.dumps(pdf_shifts, ensure_ascii=False))
            page.evaluate("() => NurungjiTest.clearYearPrint()")

            print("\nD. MEMO 칸 — 눌러서 바로 쓰기·저장·다시 열기·PDF·사진")
            mm = page.evaluate(MEMO_MEASURE)
            c.ok(mm["found"] and mm["addBtn"], "MEMO 칸과 ＋ 사진 단추가 있다")
            page.locator("#wdPage .wd-wm-body").click(position={"x": 60, "y": 120})
            page.wait_for_timeout(250)
            mm = page.evaluate(MEMO_MEASURE)
            c.ok(mm["focused"], "칸을 누르면 그 자리에서 글을 쓸 수 있다 (입력칸에 초점)")
            memo_text = "이번 주는 제주 여행. 렌터카 반납 잊지 말고\n다음 주 월요일 오전근무 확인."
            page.keyboard.type(memo_text, delay=8)
            page.wait_for_timeout(700)
            saved = page.evaluate(f"async () => (await NurungjiTest.weekMemoDebug('{WEEK_SUN}')).note")
            c.ok(saved.strip() == memo_text.strip(), "쓴 글이 그 주 일요일 기록에 저장된다",
                 f"저장값={saved!r}")
            page.evaluate("() => document.activeElement && document.activeElement.blur()")
            page.wait_for_timeout(300)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(700)
            mm = page.evaluate(MEMO_MEASURE)
            c.ok((mm["value"] or "").strip() == memo_text.strip(), "앱을 다시 열어도 메모가 남아 있다",
                 f"값={mm['value']!r}")

            # ＋ 사진 (실제 파일 고르기 단추)
            with page.expect_file_chooser() as fc:
                page.locator("#wdPage .wd-wm-add").click()
            fc.value.set_files({"name": "weekmemo.jpg", "mimeType": "image/jpeg", "buffer": jpeg_bytes()})
            page.wait_for_timeout(1400)
            mm = page.evaluate(MEMO_MEASURE)
            c.ok(len(mm["imgs"]) >= 1, "＋ 사진으로 메모 칸에 사진이 붙는다",
                 json.dumps(mm["imgs"], ensure_ascii=False))
            wk = page.evaluate(f"async () => await NurungjiTest.weekMemoDebug('{WEEK_SUN}')")
            c.ok(len(wk["photos"]) >= 1 and wk["photos"][0]["w"] == 800, "사진이 원본 화질(800×1000)로 저장된다",
                 json.dumps(wk["photos"], ensure_ascii=False))

            # 🖼️ 사진 배치 — 사진을 끌어 자리 옮기기
            page.locator("#wzPhoto").click()
            page.wait_for_timeout(250)
            img = page.locator('#wdPage .wd-wm .wd-ph').first
            img.click()                     # ① 먼저 선택 (사진 배치에서는 첫 탭은 선택만)
            page.wait_for_timeout(300)
            ib = img.bounding_box()
            page.mouse.move(ib["x"] + ib["width"] / 2, ib["y"] + ib["height"] / 2)
            page.mouse.down()
            page.mouse.move(ib["x"] + ib["width"] / 2 + 40, ib["y"] + ib["height"] / 2 + 14, steps=10)
            page.mouse.up()
            page.wait_for_timeout(800)
            wk = page.evaluate(f"async () => await NurungjiTest.weekMemoDebug('{WEEK_SUN}')")
            c.ok(bool(wk["photos"] and wk["photos"][0].get("layout")),
                 "사진 배치에서 끌어 옮기면 자리·크기가 저장된다", json.dumps(wk["photos"], ensure_ascii=False))
            page.locator("#wzPhoto").click()          # 배치 끄기
            page.wait_for_timeout(200)

            # PDF 에 글·사진이 그대로
            pdfm = page.evaluate("async () => await NurungjiTest.weekMemoPdf()")
            c.ok((pdfm["note"] or "").strip() == memo_text.strip(), "PDF MEMO 칸에 쓴 글이 그대로 찍힌다",
                 f"PDF 글={pdfm['note']!r}")
            c.ok(len(pdfm["imgs"]) >= 1, "PDF MEMO 칸에 사진도 찍힌다", json.dumps(pdfm, ensure_ascii=False))
            page.screenshot(path=str(SHOT / "test_v140_memo.png"))
            page.locator("#wdPage .wd-wm").screenshot(path=str(SHOT / "test_v140_memo_cell.png"))
            # 진짜 PDF 파일로도 확인 — 글은 벡터 텍스트로, 사진은 그림으로 들어가는지
            page.evaluate("async () => await NurungjiTest.buildWeekPrintHere()")
            page.emulate_media(media="print")
            week_pdf = SHOT / "test_v140_week.pdf"
            page.pdf(path=str(week_pdf), prefer_css_page_size=True, print_background=True)
            page.emulate_media(media="screen")
            import fitz
            doc = fitz.open(str(week_pdf))
            ptext = doc[0].get_text()
            pimgs = doc[0].get_images()
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72), alpha=False)
            pix.save(str(SHOT / "test_v140_week_pdf.png"))
            c.ok("렌터카 반납" in ptext, "PDF 종이에 MEMO 글이 벡터 텍스트로 찍힌다", ptext[:80].replace("\n", " "))
            c.ok(len(pimgs) >= 1, "PDF 종이에 메모 사진이 들어간다", f"그림 {len(pimgs)}개")
            doc.close()
            page.evaluate("() => NurungjiTest.clearYearPrint()")

            print("\nE. 사진 다른 날짜로 — 이동·복사 (일간 사진)")
            before = page.evaluate("async () => await NurungjiTest.dayPhotoLists('2026-12-03')")
            c.ok("p-doc-1203" in before["day"], "12.03 에 검사용 사진이 있다")
            page.evaluate("() => NurungjiTest.movePhoto('p-doc-1203','2026-12-03','day','2026-12-05','move')")
            page.wait_for_timeout(1200)
            src = page.evaluate("async () => await NurungjiTest.dayPhotoLists('2026-12-03')")
            dst = page.evaluate("async () => await NurungjiTest.dayPhotoLists('2026-12-05')")
            info = page.evaluate("async () => await NurungjiTest.photoInfo('p-doc-1203')")
            c.ok("p-doc-1203" not in src["day"], "이동: 원래 날짜에서 빠진다", json.dumps(src))
            c.ok("p-doc-1203" in dst["day"], "이동: 새 날짜에 들어간다", json.dumps(dst))
            c.ok(info and info["day"] == "2026-12-05", "이동: 사진 원본의 날짜도 새 날짜로 바뀐다",
                 json.dumps(info, ensure_ascii=False))
            page.evaluate("() => NurungjiTest.movePhoto('p-doc-1203','2026-12-05','day','2026-12-04','copy')")
            page.wait_for_timeout(1200)
            a = page.evaluate("async () => await NurungjiTest.dayPhotoLists('2026-12-05')")
            b = page.evaluate("async () => await NurungjiTest.dayPhotoLists('2026-12-04')")
            c.ok("p-doc-1203" in a["day"], "복사: 원래 날짜에 그대로 남는다", json.dumps(a))
            c.ok(len(b["day"]) == 1 and b["day"][0] != "p-doc-1203", "복사: 새 날짜에 새 사진으로 들어간다",
                 json.dumps(b))

            # 일간 화면 UI — 썸네일 📅 → 날짜 고르기 창
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.evaluate("() => { const t = document.querySelector('.tab[data-view=\"week\"]'); if (t) t.click(); }")
            page.wait_for_timeout(600)
            # 주간 → 12.04 칸을 눌러 일간으로
            page.locator('#wdPage .wd-day[data-date="2026-12-04"]').click()
            page.wait_for_timeout(300)
            try:
                page.wait_for_selector("#dayView:not(.hidden)", timeout=5000)
            except Exception:
                pass
            page.wait_for_timeout(600)
            c.ok(page.locator("#photoGrid .photo-thumb .thumb-move").count() >= 1,
                 "일간 사진 목록에 📅(다른 날짜로) 단추가 있다")
            page.locator("#photoGrid .photo-thumb .thumb-move").first.click()
            page.wait_for_timeout(300)
            c.ok(page.locator("#movePhotoModal").is_visible(), "📅 를 누르면 날짜 고르는 창이 뜬다")
            c.ok(page.locator("#movePhotoDate").input_value() == "2026-12-04", "창의 날짜가 그 사진 날짜로 채워진다",
                 page.locator("#movePhotoDate").input_value())
            page.screenshot(path=str(SHOT / "test_v140_move_modal.png"))
            page.locator("#movePhotoCancel").click()
            page.wait_for_timeout(200)

            print("\nF. 폰↔PC 동기화 — 주간 메모 글이·사진이 동기화 기록에 실린다")
            sync_rec = page.evaluate("""async () => {
                const local = await window.NurungjiSync._debug.buildLocal();
                const d = local.days.find(x => x.date === '2026-11-29');
                return { note: (d && d.weekMemo) ? d.weekMemo.note : null,
                         photos: (d && d.weekMemo) ? d.weekMemo.photos.map(p => p.id) : [],
                         dayPhotos: d ? d.photos.length : -1 };
            }""")
            c.ok(bool(sync_rec["note"]) and "렌터카 반납" in sync_rec["note"],
                 "동기화 기록에 이번 주 메모 글이 실린다", json.dumps(sync_rec, ensure_ascii=False))
            c.ok(len(sync_rec["photos"]) == 1, "동기화 기록에 메모 사진이 실린다",
                 json.dumps(sync_rec, ensure_ascii=False))
            c.ok(len(errors) == 0, "앱 오류(콘솔 예외) 없음", "; ".join(errors[:3]))

            print("\nG. 사용자 폰 폭 360×780 에서도 같은지")
            page.evaluate("() => NurungjiTest.setPhotoMode(false)")
            page.evaluate("() => { const t = document.querySelector('.tab[data-view=\"week\"]'); if (t) t.click(); }")
            page.wait_for_timeout(700)
            page.set_viewport_size({"width": 360, "height": 780})
            page.wait_for_timeout(900)
            m360 = page.evaluate(MEASURE)
            c.ok(abs(m360["paperW"] - 900) <= 6, "360px 폭에서도 종이 900px", str(m360["paperW"]))
            c.ok(min(x["cellW"] for x in m360["cells"]) >= 200, "360px 에서도 날짜 칸 200px 이상",
                 str(sorted(x["cellW"] for x in m360["cells"])[:2]))
            c.ok(not any(x["overlap"] for x in m360["cells"]), "360px 에서도 본문·계좌 카드 분리")
            c.ok(all(a["vClip"] <= 0.6 and a["sClip"] <= 0.6 for a in m360["acc"]), "360px 에서도 계좌 숫자 잘림 없음",
                 json.dumps([a for a in m360["acc"] if a["vClip"] > 0.6][:2], ensure_ascii=False))

            # 화면 갈무리 — 사용자에게 보여 줄 검증 컷
            page.wait_for_timeout(400)
            page.screenshot(path=str(SHOT / "test_v140_phone_week.png"))
            page.locator("#wdPage").screenshot(path=str(SHOT / "test_v140_paper.png"))
            page.locator('#wdPage .wd-day[data-date="2026-11-30"]').screenshot(path=str(SHOT / "test_v140_cell_1130.png"))
            page.locator('#wdPage .wd-day[data-date="2026-12-01"]').screenshot(path=str(SHOT / "test_v140_cell_1201.png"))
            # 70% 로 줄여 한눈에 보기
            page.evaluate("() => NurungjiTest.weekZoomTo(0.7)")
            page.wait_for_timeout(400)
            page.screenshot(path=str(SHOT / "test_v140_phone_week_70.png"))
            page.evaluate("() => NurungjiTest.weekZoomTo(1)")
            browser.close()
    finally:
        httpd.shutdown()
    return 0 if c.summary() else 1


if __name__ == "__main__":
    raise SystemExit(main())
