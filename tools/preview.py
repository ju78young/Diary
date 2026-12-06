#!/usr/bin/env python3
"""로컬 미리보기 + 스크린샷 생성 스크립트.

app/src/main/assets/www 를 http 로 띄우고, 헤드리스 Chromium 으로
주간/일간 화면을 실제 조작해 확인한 뒤 preview_weekly.png / preview_daily.png 를 남긴다.

    python3 tools/preview.py            # 스크린샷 + 기능 점검
    python3 tools/preview.py --shots    # 스크린샷만
"""
import functools
import http.server
import json
import pathlib
import re
import socketserver
import sys
import threading
import time

from pypdf import PdfReader

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
PORT = 8791
# 점검용 스크린샷은 preview_run/ 에만 남긴다 — 깃허브에 올라가는 preview_*.png 는
# 금액 숫자 없는 공개용이라 tools/doc_shots.py 가 따로 만든다.
SHOT = ROOT / "preview_run"

# 앱 버전은 build.gradle.kts 의 versionName 하나로만 정한다 — 화면·백업 표기가 늘 같아야 한다
APP_VERSION_NAME = re.search(r'versionName\s*=\s*"([^"]+)"',
                             (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")).group(1)

SEED = r"""
async () => {
  // 앱이 아직 DB 를 만들기 전에 열리면 여기서 만들어진다 — 앱과 같은 스키마(색인·meta 포함)로 만든다
  const open = () => new Promise((res, rej) => {
    const r = indexedDB.open('nurungji-diary', 3);
    r.onupgradeneeded = () => {
      const d = r.result;
      if (!d.objectStoreNames.contains('days')) d.createObjectStore('days', { keyPath: 'date' });
      if (!d.objectStoreNames.contains('photos')) {
        const st = d.createObjectStore('photos', { keyPath: 'id' });
        st.createIndex('day', 'day', { unique: false });
      }
      if (!d.objectStoreNames.contains('meta')) d.createObjectStore('meta', { keyPath: 'k' });
      if (!d.objectStoreNames.contains('months')) d.createObjectStore('months', { keyPath: 'month' });
      if (!d.objectStoreNames.contains('memos')) d.createObjectStore('memos', { keyPath: 'month' });
    };
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
  const dbx = await open();

  const makeImg = (c1, c2) => new Promise(res => {
    const c = document.createElement('canvas'); c.width = 800; c.height = 600;
    const g = c.getContext('2d');
    const grd = g.createLinearGradient(0, 0, 800, 600);
    grd.addColorStop(0, c1); grd.addColorStop(1, c2);
    g.fillStyle = grd; g.fillRect(0, 0, 800, 600);
    g.fillStyle = 'rgba(255,255,255,.55)';
    g.beginPath(); g.arc(560, 170, 90, 0, Math.PI * 2); g.fill();
    g.fillStyle = 'rgba(80,60,30,.22)';
    g.fillRect(0, 430, 800, 170);
    c.toBlob(b => res(b), 'image/jpeg', 0.9);
  });
  const imgs = [
    await makeImg('#E9C88A', '#B96B45'),
    await makeImg('#A9C8D9', '#5E7FA6'),
    await makeImg('#CBD9AE', '#6E8F5A'),
    await makeImg('#E4C7D4', '#9A5F7E')
  ];

  const mk = (date, s) => Object.assign({
    date, weather: null, temp: '', shift: null, mood: '', memo: '',
    schedules: [], photos: [],
    meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '' },
    shopping: [],
    account: { amount: '', profit: '', note: '', photos: [] },
    updatedAt: Date.now()
  }, s);

  let pi = 0;
  const attach = async (day, n, cat) => {
    const recs = [];
    for (let i = 0; i < n; i++) {
      const blob = imgs[pi++ % imgs.length];
      const thumb = await new Promise(res => {
        const url = URL.createObjectURL(blob);
        const img = new Image();
        img.onload = () => {
          const c = document.createElement('canvas');
          c.width = 240; c.height = 180;
          c.getContext('2d').drawImage(img, 0, 0, 240, 180);
          URL.revokeObjectURL(url);
          c.toBlob(b => res(b), 'image/jpeg', 0.7);
        };
        img.src = url;
      });
      const id = 'seed-' + day.date + '-' + (cat || 'p') + i;
      recs.push({ id, day: day.date, cat: cat || 'day', blob, thumb, w: 800, h: 600, ts: Date.now() });
      if (cat === 'account') day.account.photos.push({ id, w: 800, h: 600, ts: Date.now() });
      else if (cat === 'month') { /* 호출한 쪽에서 붙인다 */ }
      else day.photos.push({ id, w: 800, h: 600, ts: Date.now() });
    }
    return recs;
  };

  const rows = [
    mk('2026-11-23', {
      weather: 'cloud', temp: '4°/11°', shift: 'morning', mood: 'good',
      memo: '아침 출근. 사무실 장비 점검하고 팀장님 보고 준비.',
      schedules: [
        { id: 'a1', time: '09:00', title: '사무실 장비 점검', done: true },
        { id: 'a2', time: '14:00', title: '팀 주간 회의', done: true },
        { id: 'a3', time: '18:30', title: '퇴근 · 집 도착', done: false }
      ],
      meals: { breakfast: '토스트, 커피', lunch: '구내식당 비빔밥', dinner: '김치찌개', snack: '' },
      // 예전 형식(아침·점심·저녁 3버튼) 기록 — 새 버전에서 '하루 1회 복용'으로 읽혀야 한다
      meds: { morning: true, lunch: true, evening: true, note: '혈압약 아침 1정' },
      shopping: [{ id: 'q1', text: '우유', done: true }, { id: 'q2', text: '계란 한 판', done: false }]
    }),
    mk('2026-11-24', {
      weather: 'rain', temp: '7°/13°', shift: 'afternoon', mood: 'tired',
      memo: '오후 근무. 장비 점검 후 야간 업무 인수인계. 퇴근길 비.',
      schedules: [
        { id: 'b1', time: '14:00', title: '오후 근무 출근', done: true },
        { id: 'b2', time: '16:00', title: '장비 케이블 정비', done: true }
      ],
      meals: { breakfast: '', lunch: '잔치국수', dinner: '제육볶음', snack: '귤' },
      meds: { done: false, time: '', note: '' },
      shopping: [{ id: 'q3', text: '김치', done: false }]
    }),
    mk('2026-11-25', {
      weather: 'sunny', temp: '5°/14°', shift: 'night',
      memo: '야간 근무. 새벽 2시 종료 후 귀가.',
      schedules: [{ id: 'c1', time: '22:00', title: '야간 근무 시작', done: false }],
      meals: { breakfast: '', lunch: '', dinner: '편의점 도시락', snack: '' },
      meds: { done: true, time: '22:40', note: '야간 근무 전 복용' },
      shopping: []
    }),
    mk('2026-11-26', {
      weather: 'sunny', temp: '3°/12°', shift: 'off', mood: 'happy',
      memo: '휴무. 누룽지 산책 두 번, 낮잠.',
      schedules: [{ id: 'd1', time: '10:00', title: '누룽지 산책', done: true }],
      meals: { breakfast: '죽', lunch: '집밥', dinner: '삼겹살', snack: '호두과자' },
      meds: { done: true, time: '09:05', note: '' },
      account: { pension: '48,100,000', isa: '8,600,000', note: '', photos: [] },
      shopping: [{ id: 'q4', text: '사료', done: false }, { id: 'q5', text: '배변패드', done: false }]
    }),
    mk('2026-11-27', {
      weather: 'wind', temp: '2°/9°', shift: 'morning', mood: 'fire',
      memo: '오전 근무 마지막 날. 쇼츠메이커 로고 자동 맞춤 마무리.',
      schedules: [
        { id: 'e1', time: '09:00', title: '오전 근무 출근', done: true },
        { id: 'e2', time: '11:00', title: '업무 로그 확인', done: true },
      ],
      meals: { breakfast: '샌드위치', lunch: '김밥', dinner: '된장찌개', snack: '' },
      meds: { done: true, time: '07:50', note: '' },
      shopping: [{ id: 'q6', text: '코스트코 휴지', done: false }],
      account: {
        amount: '12,340,000원', pension: '48,500,000', isa: '8,750,000',
        note: '장 마감 후 잔고 확인. 배당금 입금.', photos: [],
        index: {
          kospi: { value: 4915.68, diff: 204.47, pct: 4.34 },
          kosdaq: { value: 708.99, diff: 53.28, pct: 8.13 },
          at: '2026-11-27T20:15:00+09:00', source: 'naver', fetchedAt: Date.now()
        }
      }
    }),
    mk('2026-11-28', {
      weather: 'sunny', temp: '1°/10°', shift: 'off', mood: 'coffee',
      memo: '신세계백화점 · 코스트코 장보기. 장바구니 챙기기.',
      schedules: [
        { id: 'f1', time: '10:30', title: '신세계백화점 장보기', done: false },
        { id: 'f2', time: '14:00', title: '코스트코', done: false }
      ],
      meals: { breakfast: '토스트', lunch: '백화점 식당가', dinner: '', snack: '' },
      meds: { done: true, time: '08:12', note: '아침약 복용 완료' },
      shopping: [
        { id: 'q7', text: '우유 2L', done: false },
        { id: 'q8', text: '계란 30구', done: false },
        { id: 'q9', text: '닭가슴살', done: true }
      ]
    }),
    mk('2026-11-29', {
      weather: 'cloud', temp: '0°/8°', shift: null, mood: 'calm',
      memo: '제주 여행 전날 밤 짐 싸기.',
      schedules: [{ id: 'g1', time: '20:00', title: '여행 가방 싸기', done: false }],
      meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
      meds: { done: false, time: '', note: '' },
      shopping: [{ id: 'q10', text: '여행용 세면도구', done: false }]
    })
  ];

  const photoRecs = [];
  for (const day of rows) {
    if (['2026-11-23', '2026-11-28'].includes(day.date)) {
      photoRecs.push(...await attach(day, day.date === '2026-11-28' ? 4 : 2, 'day'));
    }
    if (day.date === '2026-11-27') {
      photoRecs.push(...await attach(day, 1, 'account'));
    }
  }
  // 월별 정산 보관함 샘플 (11월은 금액만 — 사진은 v1.1.4 메모 캔버스에서 올린다)
  const monthRec = {
    month: '2026-11',
    items: [
      { id: 'm_maintenance', key: 'maintenance', title: '🏢 관리비 영수증', custom: false, amount: '218,400원', memo: '11월분 · 자동이체', photos: [] },
      { id: 'm_payroll', key: 'payroll', title: '💵 급여 명세서', custom: false, amount: '4,120,000원', memo: '11월 급여 (세전)', photos: [] },
      { id: 'm_assets', key: 'assets', title: '💰 월말 자산 현황', custom: false, amount: '58,300,000원', memo: '주식 + 예금 합계', photos: [] }
    ],
    updatedAt: Date.now()
  };

  // 예전(v1.1.3) ‘월별 정산’ 보관함 호환 점검용 — 10월에 사진 2장
  const octPhoto = await attach({ date: '2026-10', photos: [], account: { photos: [] } }, 2, 'month');
  const octRec = {
    month: '2026-10',
    items: [
      { id: 'm_maintenance', key: 'maintenance', title: '🏢 관리비 영수증', custom: false, amount: '196,800원', memo: '10월분', photos: [{ id: octPhoto[0].id, w: 800, h: 600, ts: Date.now() }] },
      { id: 'm_payroll', key: 'payroll', title: '💵 급여 명세서', custom: false, amount: '4,120,000원', memo: '10월 급여', photos: [{ id: octPhoto[1].id, w: 800, h: 600, ts: Date.now() }] },
      { id: 'm_assets', key: 'assets', title: '💰 월말 자산 현황', custom: false, amount: '57,750,000원', memo: '', photos: [] }
    ],
    updatedAt: Date.now()
  };

  // 모든 비동기 준비가 끝난 뒤에 트랜잭션을 연다 (IDB 트랜잭션은 이벤트 루프를 비우면 닫힌다)
  const tx = dbx.transaction(['days', 'photos', 'months'], 'readwrite');
  const daysStore = tx.objectStore('days');
  const photoStore = tx.objectStore('photos');
  const monthsStore = tx.objectStore('months');
  photoRecs.push(...octPhoto);
  for (const r of photoRecs) {
    const rec = Object.assign({}, r);
    if (rec.cat === 'month') rec.day = '2026-10';
    photoStore.put(rec);
  }
  for (const day of rows) daysStore.put(day);
  monthsStore.put(monthRec);
  monthsStore.put(octRec);
  await new Promise((res, rej) => { tx.oncomplete = res; tx.onerror = () => rej(tx.error); });
  return rows.length;
}
"""


def make_cards():
    """월별 메모 시연용 샘플 캡처 — 관리비 영수증 · 급여명세서 · 월말 자산현황 카드"""
    from PIL import Image, ImageDraw, ImageFont
    fonts = ["/workspace/work/fonts/NotoSansCJKkr-Bold.otf",
             "/workspace/work/fonts/NotoSansCJKkr-Medium.otf"]

    def F(idx, size):
        try:
            return ImageFont.truetype(fonts[idx], size)
        except Exception:  # noqa: BLE001
            return ImageFont.load_default()

    out = []

    def card(name, title, sub, rows, total_label, total, accent, footer):
        W, H = 760, 1000
        im = Image.new("RGB", (W, H), "#FFFFFF")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 14], fill=accent)
        d.text((50, 58), title, font=F(0, 50), fill="#2E3835")
        d.text((50, 126), sub, font=F(1, 27), fill="#8A7F6A")
        y = 200
        d.line([50, y, W - 50, y], fill="#DED3BD", width=3)
        y += 28
        for label, value in rows:
            d.text((60, y), label, font=F(1, 29), fill="#4A5450")
            tw = d.textlength(value, font=F(1, 29))
            d.text((W - 60 - tw, y), value, font=F(1, 29), fill="#2E3835")
            y += 54
            d.line([60, y - 14, W - 60, y - 14], fill="#F0EADC", width=2)
        y += 26
        d.text((60, y), total_label, font=F(1, 29), fill="#6B6153")
        y += 44
        d.text((60, y), total, font=F(0, 50), fill=accent)
        d.text((60, H - 88), footer, font=F(1, 25), fill="#9B917F")
        path = ROOT / "tools" / f"_sample_{name}.png"
        im.save(path)
        out.append(path)

    card("관리비", "관리비 영수증", "2026년 11월분 · 우리 집",
         [("전기료", "62,300원"), ("수도·온수", "48,600원"),
          ("지역난방", "87,500원"), ("공용관리비", "20,000원")],
         "합계", "218,400원", "#B4482F", "자동이체 · 11/25 출금")
    card("급여", "급여명세서", "2026년 11월 · 우리 회사",
         [("기본급", "3,200,000원"), ("제수당", "920,000원"),
          ("소득세·보험", "-360,000원"), ("실지급액", "3,760,000원")],
         "세전 합계", "4,120,000원", "#3F6E9A", "11/25 입금 · 계좌 확인")
    card("자산", "월말 자산현황", "2026년 11월 30일 기준",
         [("퇴직연금", "48,500,000원"), ("ISA 계좌", "8,750,000원"),
          ("주식 평가", "1,050,000원")],
         "총 자산", "58,300,000원", "#3F5533", "전월 대비 +550,000원")
    return out


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def main():
    from playwright.sync_api import sync_playwright

    SHOT.mkdir(exist_ok=True)

    shots_only = "--shots" in sys.argv
    # 점검에 쓰는 날짜를 고정한다 — 샘플 기록이 2026-11-23~29 라, 실행한 날짜가 다르면
    # ‘오늘이 속한 주’가 달라져 카드·다이어리 장이 어긋난다. 시계는 그대로 흐르고 날짜만 맞춘다.
    fixed_day = "2026-11-29"          # 샘플 기록(11-23~29)의 ‘이번 주’ — 실행 날짜와 무관하게 같은 점검
    for i, a in enumerate(sys.argv):
        if a == "--today" and i + 1 < len(sys.argv):
            fixed_day = sys.argv[i + 1]
    cards = make_cards()
    httpd = serve()
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 412, "height": 915}, device_scale_factor=2)
            if fixed_day:
                page.add_init_script("""(() => {
                  const OFFSET = new Date('%sT10:00:00+09:00').getTime() - Date.now();
                  const Real = Date;
                  class FixedDate extends Real {
                    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
                    static now() { return Real.now() + OFFSET; }
                  }
                  window.Date = FixedDate;
                })();""" % fixed_day)
            page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=10000)

            def week_list():
                """주간 탭을 목록 보기로 (v1.1.5 부터 다이어리 보기가 기본)"""
                page.click('.tab[data-view="week"]')
                page.wait_for_timeout(250)
                if page.is_visible("#weekDiary"):
                    page.click('#weekModeSeg [data-weekmode="list"]')
                page.wait_for_selector("#weekView .day-card", timeout=8000)
                page.wait_for_timeout(350)

            def click_diary_day(date_str):
                """주간 종이에서 그 날짜 칸을 누른다 — 그 날짜가 다른 주에 있으면 먼저 그 주로 간다 (v1.4.1 일~토)"""
                sel = f'#wdPage .wd-day[data-date="{date_str}"]'
                if not page.locator(sel).count():
                    page.evaluate("async (d) => await window.NurungjiTest.goWeekOf(d)", date_str)
                    page.wait_for_timeout(500)
                page.click(sel)

            def click_day_card(date_str):
                """목록 보기에서 그 날짜 카드를 누른다 — v1.4.1 일~토 주라 그 날짜가 다른 주에 있으면 먼저 그 주로 간다"""
                sel = f'.day-card[data-date="{date_str}"]'
                if not page.locator(sel).count():
                    page.evaluate("async (d) => await window.NurungjiTest.goWeekOf(d)", date_str)
                    page.wait_for_timeout(400)
                    week_list()
                page.click(sel)

            def week_diary():
                """주간 탭을 다이어리 보기로"""
                page.click('.tab[data-view="week"]')
                page.wait_for_timeout(250)
                if page.is_visible("#weekView"):
                    page.click('#weekModeSeg [data-weekmode="diary"]')
                page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
                page.wait_for_timeout(500)

            if not shots_only:
                n = page.evaluate(SEED)
                print(f"· 샘플 데이터 {n}일 기록")
                page.reload(wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=10000)
                time.sleep(0.8)

            page.screenshot(path=str(SHOT / "preview_weekly_diary_view.png"))
            print("· preview_weekly_diary_view.png 저장 (주간 다이어리 보기 · 기본)")
            week_list()
            time.sleep(0.5)
            page.screenshot(path=str(SHOT / "preview_weekly.png"))
            print("· preview_weekly.png 저장 (목록 보기)")

            def memo_canvas_box():
                return page.eval_on_selector("#memoCanvas", "e => { const r = e.getBoundingClientRect(); return {x:r.x, y:r.y, w:r.width, h:r.height}; }")

            def memo_item_box(idx):
                return page.eval_on_selector_all(
                    "#memoCanvas .mm-item",
                    "els => { const e = els[%d]; const r = e.getBoundingClientRect(); return {x:r.x, y:r.y, w:r.width, h:r.height}; }" % idx)

            def memo_edit(on=True):
                """월별 메모 ‘사진 배치’ 모드 켜고 끄기 (v1.2.2 — 기본은 꺼짐)"""
                cur = page.evaluate("() => window.NurungjiTest.memoDebug().photoMode")
                if bool(cur) != bool(on):
                    page.click("#memoPhotoMode")
                    page.wait_for_timeout(380)
                return page.evaluate("() => window.NurungjiTest.memoDebug().photoMode")

            def memo_drag_to(idx, px, py):
                """아이템을 끜어 캔버스의 (px%, py%) 자리로 옮긴다 (마우스 드래그 = 터치와 같은 포인터 이벤트)
                v1.2.1 — 선택되지 않은 항목은 첫 터치에 선택만 되므로, 먼저 골라 둔 뒤에 끈다."""
                item_id = page.eval_on_selector_all(
                    "#memoCanvas .mm-item",
                    "els => els[%d] ? els[%d].dataset.id : ''" % (idx, idx))
                if item_id:
                    page.evaluate("(id) => window.NurungjiTest.memoSelect(id)", item_id)
                    page.wait_for_timeout(140)
                cb = memo_canvas_box()
                b = memo_item_box(idx)
                tx = cb["x"] + cb["w"] * px / 100 + b["w"] / 2
                ty = cb["y"] + cb["h"] * py / 100 + b["h"] / 2
                sx, sy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
                page.mouse.move(sx, sy)
                page.mouse.down()
                page.mouse.move((sx + tx) / 2, (sy + ty) / 2, steps=8)
                page.mouse.move(tx, ty, steps=8)
                page.mouse.up()
                page.wait_for_timeout(450)

            def memo_resize(idx, dw, dh, item_id=None):
                """선택된 아이템의 오른쪽 아래 핸들을 끌어 크기를 바꾼다"""
                if item_id:
                    b = page.evaluate("""(id) => {
                        const el = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"]');
                        const r = el.getBoundingClientRect();
                        return { x: r.x, y: r.y, w: r.width, h: r.height };
                      }""", item_id)
                else:
                    b = memo_item_box(idx)
                hx, hy = b["x"] + b["w"] + 1, b["y"] + b["h"] + 1
                page.mouse.move(hx, hy)
                page.mouse.down()
                page.mouse.move(hx + dw / 2, hy + dh / 2, steps=8)
                page.mouse.move(hx + dw, hy + dh, steps=8)
                page.mouse.up()
                page.wait_for_timeout(450)

            def memo_drag_grip_to(idx, px, py):
                """글상자는 본문을 긁으면 글자 선택이므로, 위쪽 ⠿ 손잡이를 잡고 옮긴다"""
                cb = memo_canvas_box()
                b = memo_item_box(idx)
                tx = cb["x"] + cb["w"] * px / 100 + 12
                ty = cb["y"] + cb["h"] * py / 100 + 7
                sx, sy = b["x"] + 12, b["y"] + 7
                page.mouse.move(sx, sy)
                page.mouse.down()
                page.mouse.move((sx + tx) / 2, (sy + ty) / 2, steps=8)
                page.mouse.move(tx, ty, steps=8)
                page.mouse.up()
                page.wait_for_timeout(450)

            # ── 월별 메모 (자유 배치 캔버스) ────────────────────
            page.click('.tab[data-view="memo"]')
            page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
            page.wait_for_selector("#memoCanvas", timeout=6000)
            time.sleep(0.6)
            page.set_input_files("#memoPhotoInput", [str(p) for p in cards])
            page.wait_for_selector("#memoCanvas .mm-item", timeout=20000)
            time.sleep(1.4)
            # 세 장을 서로 다른 자리로 끌어 놓는다 (위에 있는 것부터 차례로)
            memo_drag_to(2, 59, 3)
            memo_drag_to(1, 31, 6)
            memo_drag_to(0, 3, 4)
            # 그 달 한 줄 메모 + 글상자
            page.click("#memoAddNote")
            page.wait_for_timeout(700)
            page.keyboard.type("관리비 218,400 · 급여 4,120,000")
            page.wait_for_timeout(500)
            memo_drag_grip_to(3, 38, 56)
            page.fill("#memoLineInput", "11월 관리비 218,400원 자동이체 · 급여 4,120,000원 입금")
            page.wait_for_timeout(3400)
            page.screenshot(path=str(SHOT / "preview_monthly_memo.png"))
            print("· preview_monthly_memo.png 저장 (월별 메모 캔버스)")
            page.click("#memoZoom")
            page.wait_for_timeout(600)
            page.screenshot(path=str(SHOT / "preview_monthly_memo_zoom.png"))
            print("· preview_monthly_memo_zoom.png 저장 (확대 보기)")
            page.click("#memoZoom")
            page.wait_for_timeout(400)

            # 주간 카드 → 일간 (금요일: 계좌 현황이 보이는 날)
            week_list()
            click_day_card('2026-11-27')
            page.wait_for_selector("#dayView:not(.hidden)", timeout=5000)
            time.sleep(0.7)
            page.screenshot(path=str(SHOT / "preview_daily.png"))
            print("· preview_daily.png 저장 (금요일)")
            page.eval_on_selector("#accountCard", "el => el.scrollIntoView({block: 'start'})")
            time.sleep(0.7)
            page.screenshot(path=str(SHOT / "preview_account.png"))
            print("· preview_account.png 저장 (계좌 현황 섹션)")

            # 토요일 화면 (계좌 숨김 확인용)
            week_list()
            click_day_card('2026-11-28')
            page.wait_for_selector("#dayView:not(.hidden)", timeout=5000)
            time.sleep(0.5)
            page.screenshot(path=str(SHOT / "preview_daily_weekend.png"))
            print("· preview_daily_weekend.png 저장 (토요일)")

            if not shots_only:
                # ---- 기능 점검 ----
                checks = []

                def ok(name, cond, detail=""):
                    checks.append((name, bool(cond), detail))

                # 1) 약 복용: 하루 1회 체크 → 누른 시각 기록 → 해제 시 시간 초기화
                ok("약 복용 초기(복용 완료)", "복용 완료" in (page.text_content("#medState") or ""),
                   page.text_content("#medState"))
                ok("복용 시각 표시", page.input_value("#medTime") == "08:12", page.input_value("#medTime"))
                page.click("#medToggle")
                page.wait_for_timeout(500)
                ok("다시 눌러 해제", "미복용" in (page.text_content("#medState") or "") and page.input_value("#medTime") == "",
                   (page.text_content("#medState") or "") + " | " + page.input_value("#medTime"))
                ok("해제 시 시간칸 숨김", page.is_hidden("#medTime"))
                page.click("#medToggle")
                page.wait_for_timeout(600)
                rec = page.input_value("#medTime")
                ok("체크 시 현재 시각 자동 기록", bool(re.match(r"^\d{2}:\d{2}$", rec or "")), rec)
                ok("복용 상태 문구", "복용 완료" in (page.text_content("#medState") or ""), page.text_content("#medState"))
                page.fill("#medTime", "06:45")
                page.dispatch_event("#medTime", "change")
                page.wait_for_timeout(600)
                ok("복용 시각 직접 수정", "06:45" in (page.text_content("#medState") or ""), page.text_content("#medState"))

                # 1-1) 날짜를 옮겨도 약 복용 기록이 섞이지 않는다 (v1.1.3 수정)
                page.click("#navNext")
                page.wait_for_timeout(800)
                ok("다음 날은 깨끗한 미복용", "미복용" in (page.text_content("#medState") or "")
                   and page.input_value("#medTime") == "" and page.is_hidden("#medTime"),
                   (page.text_content("#medState") or "") + " | " + page.input_value("#medTime"))
                ok("다음 날 제목", "11월 29일" in (page.text_content("#viewTitle") or ""), page.text_content("#viewTitle"))
                ok("다음 날 약 메모 비어 있음", page.input_value("#medNote") == "", page.input_value("#medNote"))
                page.click("#navPrev")
                page.wait_for_timeout(800)
                ok("다시 오늘로 오면 복용 기록 유지", "06:45" in (page.text_content("#medState") or "")
                   and page.input_value("#medTime") == "06:45",
                   (page.text_content("#medState") or "") + " | " + page.input_value("#medTime"))
                # 1-2) 빠르게 두 번 넘겨도 화면 날짜와 기록 날짜가 어긋나지 않는다
                page.click("#navNext")
                page.wait_for_timeout(40)
                page.click("#navNext")
                page.wait_for_timeout(1200)
                st = page.evaluate("() => window.NurungjiTest.debugState()")
                ok("빠른 이동에도 날짜 일치", st.get("day") == st.get("dataDate"), json.dumps(st, ensure_ascii=False))
                ok("빠른 이동 제목 일치", "11월 30일" in (page.text_content("#viewTitle") or ""), page.text_content("#viewTitle"))
                page.click("#navPrev")
                page.wait_for_timeout(700)
                page.click("#navPrev")
                page.wait_for_timeout(700)

                # 2) 장보기는 화면에서 완전히 빠졌다 (v1.1.7)
                ok("장보기 리스트 삭제", page.locator("#shopList").count() == 0
                   and page.locator("#addShop").count() == 0
                   and page.locator(".card-label", has_text="장보기").count() == 0)

                # 3) 식단은 점심·저녁 2칸 (아침 삭제)
                meals = page.eval_on_selector_all('#mealList input[data-meal]', "els => els.map(e => e.dataset.meal)")
                ok("식단 점심·저녁 2칸(아침 없음)", meals == ["lunch", "dinner"], ",".join(meals))
                ok("아침 칸·아침 글자 없음", "아침" not in (page.text_content("#dayView") or ""))
                page.fill('input[data-meal="dinner"]', "불고기")
                page.wait_for_timeout(700)
                ok("식단 저장", page.input_value('input[data-meal="dinner"]') == "불고기")

                # 3-1) 기분·상태 이모티콘 — 탭 한 번으로 고르고 저장
                moods_n = page.eval_on_selector_all("#moodRow .mood-btn", "els => els.length")
                ok("기분 이모티콘 10종 이상", moods_n >= 11, str(moods_n))
                ok("‘뜨밤’ 이모티콘 있음", page.locator('#moodRow .mood-btn[data-mood="steamy"]').count() == 1
                   and "뜨밤" in (page.text_content('#moodRow .mood-btn[data-mood="steamy"]') or ""))
                # 샘플 기록에 이미 고른 기분이 있어도 같은 조건에서 재도록 먼저 비운다
                page.click('#moodRow .mood-btn[data-mood=""]')
                page.wait_for_timeout(400)
                page.click('#moodRow .mood-btn[data-mood="happy"]')
                page.wait_for_timeout(500)
                saved = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-28')).mood")
                ok("기분 선택 저장", saved == "happy", str(saved))
                ok("기분 선택 표시", "기쁨" in (page.text_content("#moodState") or "")
                   and page.eval_on_selector('#moodRow .mood-btn[data-mood="happy"]', 'e => e.classList.contains("on")'),
                   page.text_content("#moodState") or "")
                page.click('#moodRow .mood-btn[data-mood="happy"]')
                page.wait_for_timeout(500)
                cleared = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-28')).mood")
                ok("같은 이모티콘 다시 누르면 해제", cleared == "", str(cleared))

                # 3-2) v1.3.6 — 여러 개를 한꺼번에 (뜨밤 + 한잔)
                page.click('#moodRow .mood-btn[data-mood="steamy"]')
                page.wait_for_timeout(350)
                page.click('#moodRow .mood-btn[data-mood="drink"]')
                page.wait_for_timeout(500)
                multi = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-28'); return { moods: d.moods || [], mood: d.mood || '' }; }")
                ok("기분 여러 개 저장", multi["moods"] == ["steamy", "drink"] and multi["mood"] == "steamy",
                   json.dumps(multi, ensure_ascii=False))
                ok("둘 다 켜진 상태로 보임",
                   page.eval_on_selector('#moodRow .mood-btn[data-mood="steamy"]', 'e => e.classList.contains("on")')
                   and page.eval_on_selector('#moodRow .mood-btn[data-mood="drink"]', 'e => e.classList.contains("on")'),
                   page.text_content("#moodState") or "")
                ok("고른 기분 이름 나란히 표시", "뜨밤" in (page.text_content("#moodState") or "")
                   and "한잔" in (page.text_content("#moodState") or ""), page.text_content("#moodState") or "")
                # 날짜 카드 배지에도 둘 다
                week_list()
                page.wait_for_timeout(400)
                card = page.text_content('.day-card[data-date="2026-11-28"] .dc-badges') or ""
                ok("날짜 카드에 고른 기분 모두 표시", "뜨밤" in card and "한잔" in card, card[:80])
                click_day_card('2026-11-28')
                page.wait_for_timeout(600)
                # ‘없음’을 누르면 모두 지워진다
                page.click('#moodRow .mood-btn[data-mood=""]')
                page.wait_for_timeout(450)
                cleared2 = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-28'); return { moods: d.moods || [], mood: d.mood || '' }; }")
                ok("‘없음’ 누르면 모두 해제", cleared2["moods"] == [] and cleared2["mood"] == "",
                   json.dumps(cleared2, ensure_ascii=False))
                page.click('#moodRow .mood-btn[data-mood=""]')
                page.wait_for_timeout(400)
                page.click('#moodRow .mood-btn[data-mood="tired"]')
                page.wait_for_timeout(500)

                # 4) 일정 추가
                page.click("#addSchedule")
                page.fill("#schTime", "19:00")
                page.fill("#schTitle", "저녁 산책")
                page.click("#schSave")
                page.wait_for_timeout(400)
                titles = page.eval_on_selector_all(".sch-item .sch-title", "els => els.map(e => e.textContent)")
                ok("일정 추가", "저녁 산책" in titles, ",".join(titles))

                # 5) 메모 자동 저장
                page.fill("#memoInput", "테스트 메모입니다.")
                page.wait_for_timeout(800)
                ok("메모 자동저장", "자동 저장" in (page.text_content("#memoState") or ""))

                # 6) 계좌 현황 — 주말·평일 자동 표시/숨김 + ON/OFF 토글
                ok("토요일 계좌 숨김", page.is_hidden("#accountCard"))
                week_list()
                click_day_card('2026-11-27')
                page.wait_for_timeout(700)
                amount = page.input_value("#accAmount")
                ok("금요일 계좌 표시", page.is_visible("#accountCard") and amount.startswith("12,340"), amount)
                # 6-1) 지수 현황표 · 퇴직연금/ISA · 전날 대비
                ok("‘오늘 손익’ 입력칸 제거", page.locator("#accProfit").count() == 0)
                ok("퇴직연금·ISA 입력칸", page.input_value("#accPension") == "48,500,000" and page.input_value("#accIsa") == "8,750,000",
                   page.input_value("#accPension") + " / " + page.input_value("#accIsa"))
                idx_text = (page.text_content("#idxTable") or "").replace("\n", " ")
                strip_text = (page.text_content("#accStrip") or "").replace("\n", " ")
                # v1.3.10 — 코스피는 한 줄 3칸 첫 칸, 코스닥은 그 아래 표
                ok("지수 현황(코스피 3칸 · 코스닥 표)", "4,915.68" in strip_text and "204.47" in strip_text
                   and "708.99" in idx_text, strip_text[:80] + " | " + idx_text[:80])
                delta = page.text_content("#accDelta") or ""
                ok("전날 대비 자동 계산", "▲ +550,000원" in delta, delta)
                ok("상승은 빨강 클래스", "up" in (page.get_attribute("#accDelta", "class") or ""), page.get_attribute("#accDelta", "class"))
                page.fill("#accPension", "50000000")
                page.wait_for_timeout(1000)
                ok("금액 콤마 자동 포맷", page.input_value("#accPension") == "50,000,000", page.input_value("#accPension"))
                delta2 = page.text_content("#accDelta") or ""
                ok("수정 후 재계산", "▲ +2,050,000원" in delta2, delta2)

                # 6-1f) v1.3.10 — 계좌 한 줄 3칸 (코스피 | 🏦 퇴직연금 | 💼 ISA)
                strip = page.evaluate("""() => {
                    const s = document.querySelector('#accStrip');
                    const cells = Array.from(s.querySelectorAll('.acc-cell')).map(c => {
                      const v = c.querySelector('.acc-v'), b = c.querySelector('.acc-s');
                      const cs = getComputedStyle(v);
                      return { k: c.querySelector('.acc-k').textContent, v: v.textContent, s: b.textContent,
                               sCls: b.className, dark: c.classList.contains('dark'),
                               vOver: v.scrollWidth - v.clientWidth, sOver: b.scrollWidth - b.clientWidth,
                               vFs: parseFloat(cs.fontSize), h: Math.round(c.getBoundingClientRect().height) };
                    });
                    const r = s.getBoundingClientRect();
                    return { cells, w: Math.round(r.width), h: Math.round(r.height) };
                  }""")
                sc = strip["cells"]
                ok("계좌 3칸이 한 줄 (코스피·퇴직연금·ISA)",
                   len(sc) == 3 and sc[0]["k"] == "코스피" and "퇴직연금" in sc[1]["k"] and "ISA" in sc[2]["k"],
                   " / ".join(c["k"] for c in sc))
                ok("3칸 수치 — 코스피 지수 · 퇴직연금 · ISA",
                   sc[0]["v"] == "4,915.68" and sc[1]["v"] == "50,000,000원" and sc[2]["v"] == "8,750,000원",
                   " / ".join(c["v"] for c in sc))
                ok("칸마다 한 줄 — 넘침 없음",
                   all(c["vOver"] <= 0 and c["sOver"] <= 0 for c in sc)
                   and len(set(c["h"] for c in sc)) == 1 and strip["h"] < 90,
                   json.dumps([[c["vOver"], c["sOver"], c["h"]] for c in sc]))
                ok("아래줄 설명 — 코스피 등락 · 전일 대비 수익률",
                   "%" in sc[0]["s"] and "%" in sc[1]["s"] and "%" in sc[2]["s"],
                   " / ".join(c["s"] for c in sc))
                ok("상승은 빨강(up)", all("up" in c["sCls"] for c in sc), " / ".join(c["sCls"] for c in sc))
                ok("셋째 칸(ISA)은 짙은 남색 판", sc[2]["dark"] is True and not sc[0]["dark"],
                   str([c["dark"] for c in sc]))

                # 6-1b) 이전 기록이 없으면 ‘첫 기록’
                page.click("#settingsBtn")
                page.click('[data-close="settingsModal"]')
                week_list()
                click_day_card('2026-11-26')
                page.wait_for_timeout(800)
                ok("이전 기록 없으면 첫 기록", "첫 기록" in (page.text_content("#accDelta") or ""), page.text_content("#accDelta"))

                # 6-1c) 구글 드라이브 패치 파일 병합 형식
                res = page.evaluate("""async () => await window.NurungjiTest.applyAccountPatch({
                    days: [{
                      date: '2026-11-29',
                      account: { pension: '49,000,000', isa: '8,800,000' },
                      index: {
                        kospi: { value: 4930.5, diff: -12.3, pct: -0.25 },
                        kosdaq: { value: 710.1, diff: 1.1, pct: 0.16 },
                        at: '2026-11-29T15:30:00+09:00'
                      }
                    }]
                  })""")
                ok("드라이브 패치 병합", bool(res) and res.get("days") == 1, json.dumps(res, ensure_ascii=False))
                week_list()
                # v1.4.1 — 목록 보기도 일~토 주: 11.29(일)는 다음 주에 있으니 한 주 넘겨서 누른다
                if not page.locator('.day-card[data-date="2026-11-29"]').count():
                    page.click("#navNext")
                    page.wait_for_timeout(600)
                click_day_card('2026-11-29')
                page.wait_for_timeout(900)
                ok("패치 올라온 날 자동 표시", page.is_visible("#accountCard") and page.input_value("#accPension") == "49,000,000",
                   page.input_value("#accPension"))
                ok("패치 지수 표시", "4,930.50" in (page.text_content("#accStrip") or ""), (page.text_content("#accStrip") or "")[:80])
                ok("하락은 파랑 + ▼", "▼ -" in (page.text_content("#accDelta") or "") and "down" in (page.get_attribute("#accDelta", "class") or ""),
                   (page.text_content("#accDelta") or ""))

                # 6-1d) 패치·불러오기 모두 ‘그 날짜’ 지수만 넣는다
                page.evaluate("""async () => await window.NurungjiTest.applyAccountPatch({
                    days: [{
                      date: '2026-11-25',
                      index: { kospi: { value: 1234.5, diff: 1, pct: 0.1 }, at: '2026-11-28T15:30:00+09:00' }
                    }]
                  })""")
                page.evaluate("async (d) => await window.NurungjiTest.goDay(d)", "2026-11-25")
                page.wait_for_timeout(700)
                ok("패치 날짜 불일치 지수는 무시", "불러오지 않았습니다" in (page.text_content("#idxTable") or "")
                   and "지수 없음" in (page.text_content("#accStrip") or ""),
                   (page.text_content("#idxTable") or "")[:70] + " | " + (page.text_content("#accStrip") or "")[:40])

                # 6-1e) 지수 불러오기: 보고 있는 날짜와 다른 시세는 거부하고 안내만
                page.evaluate("async (d) => await window.NurungjiTest.goDay(d)", "2026-11-20")
                page.wait_for_timeout(600)
                payload_wrong = {
                    "datas": [
                        {"itemCode": "KOSPI", "closePriceRaw": "4,915.68", "compareToPreviousClosePriceRaw": "204.47",
                         "fluctuationsRatioRaw": "4.34", "localTradedAt": "2026-11-27T15:30:00+09:00"},
                        {"itemCode": "KOSDAQ", "closePriceRaw": "708.99", "compareToPreviousClosePriceRaw": "53.28",
                         "fluctuationsRatioRaw": "8.13", "localTradedAt": "2026-11-27T15:30:00+09:00"},
                    ]
                }
                r = page.evaluate("async (p) => await window.NurungjiTest.applyIndexToDay('2026-11-20', p)", payload_wrong)
                ok("다른 날짜 지수 입력 거부", r.get("ok") is False, json.dumps(r, ensure_ascii=False))
                ok("거부 안내(YYYY-MM-DD 기준)", "2026-11-20 기준 마감 지수가 아직 없습니다" in (page.text_content("#idxNote") or ""),
                   (page.text_content("#idxNote") or "")[:90])
                ok("거부 뒤에도 지수 표 비어 있음", "불러오지 않았습니다" in (page.text_content("#idxTable") or "")
                   and "지수 없음" in (page.text_content("#accStrip") or ""),
                   (page.text_content("#idxTable") or "")[:60])
                payload_ok = json.loads(json.dumps(payload_wrong).replace("2026-11-27T15:30", "2026-11-20T15:30"))
                r = page.evaluate("async (p) => await window.NurungjiTest.applyIndexToDay('2026-11-20', p)", payload_ok)
                ok("같은 날짜 지수는 입력", r.get("ok") is True and "4,915.68" in (page.text_content("#accStrip") or ""),
                   json.dumps(r, ensure_ascii=False) + " | " + (page.text_content("#accStrip") or "")[:60])
                # 이어지는 점검은 다시 11-29 화면에서 한다
                page.evaluate("async (d) => await window.NurungjiTest.goDay(d)", "2026-11-29")
                page.wait_for_timeout(700)
                if page.is_hidden("#idxEdit"):
                    page.click("#idxManual")
                page.wait_for_timeout(400)
                ok("수동 지수 입력칸", page.is_visible("#idxEdit") and page.input_value("#idxKospiVal") == "4,930.50",
                   page.get_attribute("#idxEdit", "class") + " | " + page.input_value("#idxKospiVal"))
                page.fill("#idxKospiVal", "4,940.10")
                page.fill("#idxKospiDiff", "9.60")
                page.click("#idxSave")
                page.wait_for_timeout(700)
                ok("수동 지수 저장", "4,940.10" in (page.text_content("#accStrip") or "") and page.is_hidden("#idxEdit"),
                   (page.text_content("#accStrip") or "")[:80])
                week_list()
                click_day_card('2026-11-27')
                page.wait_for_timeout(700)

                page.click("#settingsBtn")
                page.click('#accModeSeg .seg-btn[data-mode="off"]')
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(600)
                ok("OFF 토글 시 숨김", page.is_hidden("#accountCard"))

                page.click("#settingsBtn")
                page.click('#accModeSeg .seg-btn[data-mode="always"]')
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(500)
                week_list()
                click_day_card('2026-11-28')
                page.wait_for_timeout(600)
                ok("‘항상 표시’는 주말에도 보임", page.is_visible("#accountCard"))

                page.click("#settingsBtn")
                page.click('#accModeSeg .seg-btn[data-mode="auto"]')
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(400)
                ok("개장일 규칙 복귀", page.is_hidden("#accountCard"))

                # 6-2) 월별 메모 (v1.1.4) — 1~12월 버튼 · 자유 배치 · 저장 · 다시 열어도 유지
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
                page.wait_for_selector("#memoCanvas", timeout=6000)
                page.wait_for_timeout(800)
                pills = page.eval_on_selector_all(".memo-pill", "els => els.map(e => e.textContent)")
                ok("월별 메모 12개 버튼", len(pills) == 12 and pills[0] == "1월 메모" and pills[11] == "12월 메모",
                   ",".join(pills))
                ok("11월 메모 선택 표시", (page.eval_on_selector(".memo-pill.on", "e => e.textContent") or "") == "11월 메모",
                   page.eval_on_selector(".memo-pill.on", "e => e.textContent"))
                ok("월별 메모 제목", "2026년 11월 메모" in (page.text_content("#viewTitle") or ""), page.text_content("#viewTitle"))
                ok("월간 달력은 없어짐", page.locator("#monthGrid").count() == 0 and page.locator(".m-cell").count() == 0
                   and page.locator('.tab[data-view="month"]').count() == 0)
                ok("탭 3개(일간·주간·월별 메모)", page.eval_on_selector_all(".tab", "els => els.map(e => e.textContent)") == ["일간", "주간", "월별 메모"],
                   str(page.eval_on_selector_all(".tab", "els => els.map(e => e.textContent)")))

                # ── v1.2.2 — ‘🖼️ 사진 배치’가 꺼져 있으면 종이처럼 보기만 한다 ──
                off_state = page.evaluate("() => window.NurungjiTest.memoDebug()")
                off_btn = (page.text_content("#memoPhotoMode") or "").strip()
                ok("사진 배치 기본은 꺼짐",
                   off_state.get("photoMode") is False and off_btn == "🖼️ 사진 배치"
                   and page.get_attribute("#memoPhotoMode", "aria-pressed") == "false"
                   and "edit-mode" not in (page.get_attribute("#memoView", "class") or ""),
                   f"mode={off_state.get('photoMode')} 버튼='{off_btn}'")
                ok("종이 보기에서 아래 편집 툴바 숨김", page.is_hidden("#memoTools"))
                v_del = page.locator("#memoCanvas .mm-del:visible").count()
                v_handle = page.locator("#memoCanvas .mm-handle:visible").count()
                ok("종이 보기에서 ✕·선택 테두리·모서리 손잡이 숨김", v_del == 0 and v_handle == 0,
                   f"✕ {v_del}개 · 손잡이 {v_handle}개")
                cs_off = page.eval_on_selector("#memoCanvas .mm-item",
                    "e => { const cs = getComputedStyle(e); return cs.pointerEvents + '|' + cs.touchAction + '|' + cs.cursor; }")
                ok("종이 보기에서 사진이 손가락을 받지 않음(스크롤·확대 그대로)", cs_off.startswith("none"), cs_off)
                # 아무리 끌어도 선택·이동이 없다 (마우스 = 터치와 같은 포인터 이벤트)
                off_items0 = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items")
                b0 = memo_item_box(0)
                page.mouse.move(b0["x"] + b0["w"] / 2, b0["y"] + b0["h"] / 2)
                page.mouse.down()
                page.mouse.move(b0["x"] + b0["w"] / 2 + 40, b0["y"] + b0["h"] / 2 + 26, steps=8)
                page.mouse.up()
                page.wait_for_timeout(500)
                off_after = page.evaluate("() => window.NurungjiTest.memoDebug()")
                it0 = off_after["rec"]["items"][0]
                ok("종이 보기에서 사진을 끌어도 자리 그대로·미선택",
                   abs(it0["x"] - off_items0[0]["x"]) < 0.01 and abs(it0["y"] - off_items0[0]["y"]) < 0.01
                   and off_after.get("sel") is None,
                   f"{off_items0[0]['x']:.2f},{off_items0[0]['y']:.2f} → {it0['x']:.2f},{it0['y']:.2f} · 선택 {off_after.get('sel')}")
                # 터치 포인터로도 자리·선택이 그대로다
                page.evaluate("""(a) => {
                    const el = document.querySelectorAll('#memoCanvas .mm-item')[a.idx];
                    const r = el.getBoundingClientRect();
                    const base = { bubbles: true, cancelable: true, pointerId: 9, pointerType: 'touch', isPrimary: true, button: 0 };
                    const send = (type, ax, ay, target) => target.dispatchEvent(new PointerEvent(type, Object.assign({}, base, {
                      clientX: r.x + r.width / 2 + ax, clientY: r.y + r.height / 2 + ay })));
                    send('pointerdown', 0, 0, el);
                    send('pointermove', a.dx / 2, a.dy / 2, window);
                    send('pointermove', a.dx, a.dy, window);
                    send('pointerup', a.dx, a.dy, window);
                  }""", {"idx": 1, "dx": 46, "dy": 28})
                page.wait_for_timeout(500)
                touch_off = page.evaluate("() => window.NurungjiTest.memoDebug()")
                it1 = touch_off["rec"]["items"][1]
                ok("종이 보기에서 손가락으로 그어도 자리 그대로·미선택",
                   abs(it1["x"] - off_items0[1]["x"]) < 0.01 and abs(it1["y"] - off_items0[1]["y"]) < 0.01
                   and touch_off.get("sel") is None,
                   f"{off_items0[1]['x']:.2f},{off_items0[1]['y']:.2f} → {it1['x']:.2f},{it1['y']:.2f} · 선택 {touch_off.get('sel')}")
                # v1.3.3 — 종이 보기에서 사진을 톡하면 ‘크게 보기’가 열린다 (선택은 없다)
                b1 = memo_item_box(1)
                page.mouse.click(b1["x"] + b1["w"] / 2, b1["y"] + b1["h"] / 2)
                page.wait_for_timeout(600)
                lb_open = page.is_visible("#lightbox")
                ok("종이 보기에서 사진을 톡하면 크게 보기(선택 없음)",
                   page.evaluate("() => window.NurungjiTest.memoDebug().sel") is None,
                   str(page.evaluate("() => window.NurungjiTest.memoDebug().sel")) + f" · 크게보기 {lb_open}")
                if lb_open:
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(400)
                # 확대해서 손가락으로 밀어도 사진이 걸리지 않는다
                page.click("#memoZoom")
                page.wait_for_timeout(600)
                zb = memo_item_box(0)
                page.mouse.move(zb["x"] + zb["w"] / 2, zb["y"] + zb["h"] / 2)
                page.mouse.down()
                page.mouse.move(zb["x"] + zb["w"] / 2 - 60, zb["y"] + zb["h"] / 2, steps=8)
                page.mouse.up()
                page.wait_for_timeout(500)
                zoom_off = page.evaluate("() => window.NurungjiTest.memoDebug()")
                ok("확대해서 밀어도 사진 자리·선택 그대로",
                   abs(zoom_off["rec"]["items"][0]["x"] - it0["x"]) < 0.01 and zoom_off.get("sel") is None,
                   f"x {it0['x']:.2f} → {zoom_off['rec']['items'][0]['x']:.2f} · 선택 {zoom_off.get('sel')}")
                page.click("#memoZoom")
                page.wait_for_timeout(400)

                # ── ‘🖼️ 사진 배치’를 켜면 v1.2.1 규칙 그대로 동작한다 ──
                page.click("#memoPhotoMode")
                page.wait_for_timeout(420)
                on_state = page.evaluate("() => window.NurungjiTest.memoDebug()")
                on_btn = (page.text_content("#memoPhotoMode") or "").strip()
                ok("사진 배치 켜기 — 버튼이 ‘배치 중’",
                   on_state.get("photoMode") is True and on_btn == "🖼️ 배치 중"
                   and page.get_attribute("#memoPhotoMode", "aria-pressed") == "true"
                   and "edit-mode" in (page.get_attribute("#memoView", "class") or ""),
                   f"mode={on_state.get('photoMode')} 버튼='{on_btn}'")
                on_del = page.locator("#memoCanvas .mm-del:visible").count()
                ok("배치 중에는 편집 툴바·✕ 표시", page.is_visible("#memoTools") and on_del == 3, str(on_del))
                ok("배치 중에는 사진이 손가락을 받음",
                   page.eval_on_selector("#memoCanvas .mm-item", "e => getComputedStyle(e).pointerEvents") == "auto")
                b2 = memo_item_box(0)
                page.mouse.click(b2["x"] + b2["w"] / 2, b2["y"] + b2["h"] / 2)
                page.wait_for_timeout(450)
                ok("배치 중 첫 톡에 선택", page.evaluate("() => window.NurungjiTest.memoDebug().sel") == off_items0[0]["id"],
                   str(page.evaluate("() => window.NurungjiTest.memoDebug().sel")))
                if page.is_visible("#lightbox"):
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(300)
                # 완료를 누르면 배치가 끝나고 선택도 풀린다
                page.click("#mmDone")
                page.wait_for_timeout(450)
                done_state = page.evaluate("() => window.NurungjiTest.memoDebug()")
                ok("완료를 누르면 배치 종료(선택 해제)",
                   done_state.get("photoMode") is False and done_state.get("sel") is None
                   and page.is_hidden("#memoTools") and page.is_hidden("#memoCanvas .mm-del"),
                   f"mode={done_state.get('photoMode')} sel={done_state.get('sel')}")
                memo_edit(True)          # 이어지는 v1.2.1 규칙 점검을 위해 다시 켜 둔다
                page.wait_for_timeout(300)
                ok("다시 켜면 이전 선택은 없다", page.evaluate("() => window.NurungjiTest.memoDebug().sel") is None)

                # 360px 폭(작은 폰)에서도 상단 버튼 4개가 넘치지 않고 두 줄 안에 들어온다
                page.set_viewport_size({"width": 360, "height": 780})
                page.wait_for_timeout(700)
                narrow = page.evaluate("""() => {
                    const bar = document.querySelector('.memo-topbar');
                    const btns = Array.from(bar.querySelectorAll('.mini-btn'));
                    const tops = btns.map(b => b.getBoundingClientRect().top).sort((a, b) => a - b);
                    let rows = 1;
                    for (let i = 1; i < tops.length; i++) if (tops[i] - tops[i - 1] > 12) rows++;
                    return {
                      n: btns.length,
                      labels: btns.map(b => b.textContent.trim()),
                      rows,
                      maxRight: Math.max.apply(null, btns.map(b => b.getBoundingClientRect().right)),
                      over: bar.scrollWidth - bar.clientWidth,
                      vw: innerWidth
                    };
                  }""")
                ok("360px 폭에서도 사진·글상자·확대·사진 배치 버튼이 넘치지 않음",
                   narrow["n"] == 4 and narrow["over"] <= 1 and narrow["maxRight"] <= narrow["vw"]
                   and narrow["rows"] <= 2,
                   f"{narrow['n']}개 · {narrow['rows']}줄 · 오른끝 {narrow['maxRight']:.0f}/{narrow['vw']} · 넘침 {narrow['over']}")
                page.screenshot(path=str(SHOT / "preview_v122_memo_360.png"))
                print("· preview_v122_memo_360.png 저장 (360px 폭 월별 메모 상단 버튼)")
                page.set_viewport_size({"width": 412, "height": 915})
                page.wait_for_timeout(600)

                st = page.evaluate("() => window.NurungjiTest.memoDebug()")
                m_items = (st.get("rec") or {}).get("items") or []
                ok("올린 사진 3장", len([i for i in m_items if i["type"] == "photo"]) == 3,
                   json.dumps(m_items, ensure_ascii=False)[:180])
                ok("글상자 저장", any(i["type"] == "note" and "218,400" in i.get("text", "") for i in m_items),
                   json.dumps([i.get("text") for i in m_items], ensure_ascii=False)[:120])
                ok("한 줄 메모 저장", "218,400" in (page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).note") or ""),
                   page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).note"))

                # 끌어 옮기기 — 마우스(터치와 같은 포인터 이벤트)로 옮기면 좌표가 바뀌고 저장된다
                # v1.2.1 — 선택되지 않은 사진·글상자는 먼저 선택만 되고 끌려가지 않는다
                def memo_drag_px(idx, dx, dy):
                    """아이템을 화면 픽셀만큼 끌어 본다 (20px 정도 살짝 끄는 시험)"""
                    b = memo_item_box(idx)
                    sx, sy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
                    page.mouse.move(sx, sy)
                    page.mouse.down()
                    page.mouse.move(sx + dx / 2, sy + dy / 2, steps=6)
                    page.mouse.move(sx + dx, sy + dy, steps=6)
                    page.mouse.up()
                    page.wait_for_timeout(450)

                before = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items")[0]
                page.evaluate("() => window.NurungjiTest.memoSelect(null)")
                page.wait_for_timeout(250)
                memo_drag_px(0, 20, 0)
                still = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items")[0]
                sel_now = page.evaluate("() => window.NurungjiTest.memoDebug().sel")
                ok("미선택 사진을 20px 끌어도 자리 그대로",
                   abs(still["x"] - before["x"]) < 0.01 and abs(still["y"] - before["y"]) < 0.01,
                   f"{before['x']:.2f},{before['y']:.2f} → {still['x']:.2f},{still['y']:.2f}")
                ok("미선택 사진은 먼저 선택만", sel_now == before["id"], f"선택 {sel_now} / 사진 {before['id']}")
                stored_still = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[before["id"]]
                ok("20px 끌기 뒤에 저장된 자리도 그대로",
                   abs(stored_still["x"] - before["x"]) < 0.01 and abs(stored_still["y"] - before["y"]) < 0.01,
                   f"{before['x']:.2f},{before['y']:.2f} → {stored_still['x']:.2f},{stored_still['y']:.2f}")
                # 선택된 사진을 다시 끌면 그때 옮겨지고 저장된다
                memo_drag_to(0, 8, 22)
                page.wait_for_timeout(700)
                saved = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}
                moved = saved.get(before["id"], {})
                ok("끌어서 이동(좌표 저장)", abs(moved.get("x", -99) - 8) < 4 and abs(moved.get("y", -99) - 22) < 4,
                   f"{before['x']:.1f},{before['y']:.1f} → {moved.get('x'):.1f},{moved.get('y'):.1f}")
                memo_drag_to(0, 4, 6)

                # 손가락(터치 포인터)으로도 같은 방식으로 끌린다 — pointerType=touch 이벤트
                #    v1.2.1: 첫 터치는 선택만, 선택된 뒤의 터치 드래그가 상자를 옮긴다
                def memo_touch(idx, dx, dy):
                    page.evaluate("""(a) => {
                        const el = document.querySelectorAll('#memoCanvas .mm-item')[a.idx];
                        const r = el.getBoundingClientRect();
                        const base = { bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch', isPrimary: true, button: 0 };
                        const send = (type, ax, ay, target) => target.dispatchEvent(new PointerEvent(type, Object.assign({}, base, {
                          clientX: r.x + r.width / 2 + ax, clientY: r.y + r.height / 2 + ay
                        })));
                        send('pointerdown', 0, 0, el);
                        send('pointermove', a.dx / 2, a.dy / 2, window);
                        send('pointermove', a.dx, a.dy, window);
                        send('pointerup', a.dx, a.dy, window);
                      }""", {"idx": idx, "dx": dx, "dy": dy})
                    page.wait_for_timeout(600)

                touch_before = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items[1]")
                page.evaluate("() => window.NurungjiTest.memoSelect(null)")
                page.wait_for_timeout(200)
                memo_touch(1, 32, 20)
                touch_sel = page.evaluate("() => window.NurungjiTest.memoDebug().sel")
                touch_still = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items[1]")
                ok("터치 첫 접촉은 선택만(자리 그대로)",
                   touch_sel == touch_before["id"] and abs(touch_still["x"] - touch_before["x"]) < 0.01
                   and abs(touch_still["y"] - touch_before["y"]) < 0.01,
                   f"선택 {touch_sel} / {touch_before['x']:.1f},{touch_before['y']:.1f} → {touch_still['x']:.1f},{touch_still['y']:.1f}")
                memo_touch(1, 32, 20)
                page.wait_for_timeout(800)
                touch_after = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[touch_before["id"]]
                ok("터치 포인터로 드래그", touch_after["x"] > touch_before["x"] + 4 and touch_after["y"] > touch_before["y"] + 3,
                   f"{touch_before['x']:.1f},{touch_before['y']:.1f} → {touch_after['x']:.1f},{touch_after['y']:.1f}")
                memo_drag_to(1, 31, 6)

                # 오른쪽 아래 핸들로 크기 조절 (사진은 비율 유지)
                page.wait_for_timeout(900)
                if page.is_visible("#lightbox"):
                    page.keyboard.press("Escape")
                # v1.2.1 — 선택된 사진만 크기 조절된다: 먼저 그 사진을 고른다
                page.evaluate("(id) => window.NurungjiTest.memoSelect(id)", before["id"])
                page.wait_for_timeout(300)
                ok("크기 조절 전 사진 선택", page.evaluate("() => window.NurungjiTest.memoDebug().sel") == before["id"],
                   str(page.evaluate("() => window.NurungjiTest.memoDebug().sel")))
                if page.is_visible("#lightbox"):
                    page.keyboard.press("Escape")
                w0, h0 = saved[before["id"]]["w"], saved[before["id"]]["h"]
                # 다른 사진에 가려진 모서리는 잡히지 않으므로, 실제 쓰는 방식대로 먼저 ‘앞으로’ 올린다
                page.click("#mmFront")
                page.wait_for_timeout(400)
                memo_resize(0, 26, 30, before["id"])
                page.wait_for_timeout(700)
                resized = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[before["id"]]
                ar_ok = abs((resized["w"] * (297 / 210) / resized["h"]) - resized["ar"]) < 0.05
                ok("핸들로 크기 조절", resized["w"] > w0 + 1 and resized["h"] > h0 + 1, f"{w0:.1f}x{h0:.1f} → {resized['w']:.1f}x{resized['h']:.1f}")
                ok("사진 비율 유지", ar_ok, f"w={resized['w']:.2f} h={resized['h']:.2f} ar={resized['ar']:.3f}")
                ok("크기 조절 뒤에도 캔버스 안", 0 <= resized["x"] and resized["x"] + resized["w"] <= 100.5
                   and 0 <= resized["y"] and resized["y"] + resized["h"] <= 100.5,
                   f"x={resized['x']:.1f} y={resized['y']:.1f} w={resized['w']:.1f} h={resized['h']:.1f}")

                # [크기 -] [크기 +] [앞으로]
                wb = resized["w"]
                page.click("#mmSizeUp")
                page.wait_for_timeout(500)
                up = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items.find(i => i.id === '%s')" % before["id"])
                ok("크기 + 버튼", up["w"] > wb, f"{wb:.1f} → {up['w']:.1f}")
                page.click("#mmSizeDown")
                page.wait_for_timeout(500)
                dn = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items.find(i => i.id === '%s')" % before["id"])
                ok("크기 - 버튼", dn["w"] < up["w"], f"{up['w']:.1f} → {dn['w']:.1f}")
                zmax = max(i["z"] for i in page.evaluate("() => window.NurungjiTest.memoDebug().rec.items"))
                page.click("#mmFront")
                page.wait_for_timeout(500)
                front = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items.find(i => i.id === '%s')" % before["id"])
                ok("앞으로(맨 위로)", front["z"] > zmax, f"{zmax} → {front['z']}")

                # 글상자 추가 → 글자 입력 → 삭제
                n_before = len(page.evaluate("() => window.NurungjiTest.memoDebug().rec.items"))
                page.click("#memoAddNote")
                page.wait_for_timeout(700)
                page.keyboard.type("테스트 글상자")
                page.wait_for_timeout(600)
                note_items = [i for i in page.evaluate("() => window.NurungjiTest.memoDebug().rec.items") if i["type"] == "note"]
                ok("글상자 추가·입력", len(note_items) == 2 and any(i["text"] == "테스트 글상자" for i in note_items),
                   json.dumps([i.get("text") for i in note_items], ensure_ascii=False))
                page.click("#mmDelete")
                page.wait_for_timeout(900)
                n_after = len(page.evaluate("() => window.NurungjiTest.memoDebug().rec.items"))
                ok("삭제 버튼(확인창 없이 바로)", n_after == n_before and page.is_hidden("#confirmModal"), f"{n_before} → {n_after}")

                # 탭을 오가도 배치 유지 → 새로고침해도 유지
                keep = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}
                page.click('.tab[data-view="week"]')
                page.wait_for_timeout(500)
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoCanvas .mm-item", timeout=6000)
                page.wait_for_timeout(700)
                back = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}
                same = all(abs(keep[k]["x"] - back[k]["x"]) < 0.01 and abs(keep[k]["w"] - back[k]["w"]) < 0.01 for k in keep if k in back)
                ok("탭을 오가도 배치 유지", same and len(back) == len(keep), f"{len(keep)}개 → {len(back)}개")

                page.reload(wait_until="load")
                page.wait_for_selector("#wdPage .wd-grid", timeout=10000)
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoCanvas .mm-item", timeout=8000)
                page.wait_for_timeout(800)
                reloaded = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}
                same2 = all(abs(keep[k]["x"] - reloaded[k]["x"]) < 0.01 and abs(keep[k]["y"] - reloaded[k]["y"]) < 0.01
                            and abs(keep[k]["w"] - reloaded[k]["w"]) < 0.01 for k in keep if k in reloaded)
                ok("새로고침해도 배치 유지", same2 and len(reloaded) == len(keep), f"{len(keep)}개 → {len(reloaded)}개")
                ok("새로고침 뒤에도 그림 표시", page.locator("#memoCanvas .mm-item img").count() == 3,
                   str(page.locator("#memoCanvas .mm-item img").count()))

                # 예전 ‘월별 정산’ 보관함 호환 — 10월 사진 2장이 캔버스로, 금액은 아래 기록에
                page.click('.memo-pill[data-month="10"]')
                page.wait_for_timeout(1000)
                oct_items = page.evaluate("() => window.NurungjiTest.memoDebug().rec.items")
                ok("예전 보관함 사진 자동 이동(10월)", len(oct_items) == 2, str(len(oct_items)))
                ok("예전 보관함 금액 표시", page.is_visible("#memoLegacy") and "옮겨 두었습니다" in (page.text_content("#memoLegacy") or ""),
                   (page.text_content("#memoLegacy") or "")[:120])
                page.click('.memo-pill[data-month="11"]')
                page.wait_for_timeout(900)
                ok("11월 예전 정산 금액 보임", "218,400원" in (page.text_content("#memoLegacy") or ""),
                   (page.text_content("#memoLegacy") or "")[:120])
                # 빈 달은 깔끔한 빈 캔버스
                page.click('.memo-pill[data-month="3"]')
                page.wait_for_timeout(900)
                ok("빈 달은 빈 캔버스", page.locator("#memoCanvas .mm-item").count() == 0 and page.is_visible("#memoCanvas .memo-empty"))
                # v1.2.3 — 월별 메모 `＋ 사진` 은 원본 해상도·화질 그대로 저장·표시·PDF (사용자 지시)
                from PIL import Image as _PIL, ImageDraw as _PILDraw
                big_memo = ROOT / "tools" / "_big_memo.png"
                # 폰 세로 캡처 크기(1440×3088) — 글자가 또렷해야 하는 영수증·급여명세서 캡처를 흉내 낸다
                _shot = _PIL.new("RGB", (1440, 3088), (250, 249, 245))
                _sd = _PILDraw.Draw(_shot)
                for _yy in range(120, 3000, 84):
                    _sd.rectangle([80, _yy, 120 + (_yy * 7) % 1100, _yy + 12], fill=(70, 70, 70))
                _shot.save(big_memo)
                off_before_add = page.evaluate("() => window.NurungjiTest.memoDebug().photoMode")
                with page.expect_file_chooser() as _fc:
                    page.click("#memoAddPhoto")
                ok("＋ 사진을 누르면 네이티브에 원본 화질 모드 전달",
                   page.evaluate("() => window.NurungjiTest.photoPickMode()") == "memo",
                   str(page.evaluate("() => window.NurungjiTest.photoPickMode()")))
                _fc.value.set_files(str(big_memo))
                page.wait_for_selector("#memoCanvas .mm-item", timeout=15000)
                page.wait_for_timeout(1200)
                ok("＋ 사진으로 올리면 사진 배치가 저절로 켜짐",
                   off_before_add is False and page.evaluate("() => window.NurungjiTest.memoDebug().photoMode") is True
                   and (page.text_content("#memoPhotoMode") or "").strip() == "🖼️ 배치 중",
                   f"{off_before_add} → {page.evaluate('() => window.NurungjiTest.memoDebug().photoMode')}")
                meta_memo = page.evaluate("""async () => {
                    const r = await window.NurungjiTest.getMemo('2026-03');
                    const it = r.items[r.items.length - 1];
                    const p = await window.NurungjiTest.getPhoto(it.photoId);
                    return { w: p.w, h: p.h, type: p.blob.type, size: p.blob.size, pid: it.photoId };
                  }""")
                ok("메모 사진은 원본 1440×3088 그대로 저장",
                   meta_memo.get("w") == 1440 and meta_memo.get("h") == 3088,
                   json.dumps(meta_memo, ensure_ascii=False))
                ok("메모 사진은 다시 압축하지 않고 원본 PNG 그대로",
                   meta_memo.get("type") == "image/png" and meta_memo.get("size") == big_memo.stat().st_size,
                   f"{meta_memo.get('type')} {meta_memo.get('size')}B / 원본 {big_memo.stat().st_size}B")
                ok("메모 화면 그림도 원본 해상도(1440)로 표시",
                   page.evaluate("() => { const im = document.querySelector('#memoCanvas .mm-item img'); return im ? im.naturalWidth : 0; }") == 1440,
                   str(page.evaluate("() => { const im = document.querySelector('#memoCanvas .mm-item img'); return im ? im.naturalWidth : 0; }")))
                ok("월별 메모 ＋ 사진에 원본 화질 안내", "원본 화질" in (page.get_attribute("#memoAddPhoto", "title") or ""),
                   str(page.get_attribute("#memoAddPhoto", "title")))
                ok("사진을 고른 뒤 모드는 일반(1080px)으로 되돌아감",
                   page.evaluate("() => window.NurungjiTest.photoPickMode()") == "daily",
                   str(page.evaluate("() => window.NurungjiTest.photoPickMode()")))

                # ✂️ 자르기 — 1080px 로 줄이지 않고 자른 영역의 원본 픽셀 그대로 저장
                page.click("#memoCanvas .mm-item")
                page.wait_for_timeout(350)
                page.click("#mmCrop")
                page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                page.wait_for_timeout(500)
                page.click('#cropRatios .mini-btn[data-ratio="1:1"]')
                page.wait_for_timeout(300)
                page.click("#cropApply")
                page.wait_for_timeout(1600)
                crop_memo = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", meta_memo.get("pid"))
                ok("메모 사진을 잘라도 원본 픽셀 유지(1080px 로 줄지 않음)",
                   bool(crop_memo) and abs(crop_memo["w"] - crop_memo["h"]) <= 1
                   and crop_memo["w"] >= 1200 and crop_memo["w"] <= 1440,
                   json.dumps(crop_memo, ensure_ascii=False))

                # 1년 PDF 의 ○월 메모 장에도 원본 해상도 그대로 들어가는지
                page.evaluate("async () => { await window.NurungjiTest.buildYearPrint(2026, { month: 3 }); }")
                page.wait_for_timeout(600)
                try:
                    page.wait_for_function("""() => {
                        const im = document.querySelector('.year-page[data-page="memo-03"] img.yq-photo');
                        return im && im.naturalWidth > 0;
                      }""", timeout=6000)
                except Exception:
                    pass
                pdf_memo_w = page.evaluate("""() => {
                    const im = document.querySelector('.year-page[data-page="memo-03"] img.yq-photo');
                    return im ? im.naturalWidth : 0;
                  }""")
                ok("1년 PDF ○월 메모 사진도 원본 픽셀(1080 이상)로 들어감", pdf_memo_w >= 1080, str(pdf_memo_w))
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.wait_for_timeout(300)
                page.click("#memoCanvas .mm-item")
                page.wait_for_timeout(300)
                if page.is_visible("#lightbox"):
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(300)
                    page.click("#memoCanvas .mm-item")
                    page.wait_for_timeout(300)
                page.click("#mmDelete")
                page.wait_for_timeout(1000)
                ok("메모 사진 삭제(확인창 없이 바로)", page.locator("#memoCanvas .mm-item").count() == 0
                   and page.is_hidden("#confirmModal"), str(page.locator("#memoCanvas .mm-item").count()))
                big_memo.unlink(missing_ok=True)
                page.click('.memo-pill[data-month="11"]')
                page.wait_for_timeout(900)
                page.wait_for_function("() => !!document.querySelector('#memoCanvas .mm-item')", timeout=6000)

                # 7) JSON 내보내기 (브라우저 다운로드)
                page.click("#settingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                with page.expect_download() as dl:
                    page.click("#exportJson")
                d = dl.value
                path = ROOT / "tools" / "_export_test.json"
                d.save_as(str(path))
                data = json.loads(path.read_text(encoding="utf-8"))
                day28 = [x for x in data["days"] if x["date"] == "2026-11-28"][0]
                ok("JSON 내보내기 형식", data["app"] == "nurungji-weekly-diary" and len(data["days"]) >= 7,
                   str(len(data["days"])) + "일")
                ok("백업에 식단 포함", day28["meals"]["dinner"] == "불고기", json.dumps(day28["meals"], ensure_ascii=False))
                ok("백업에 약 복용 포함", day28["meds"].get("done") is True and day28["meds"].get("time") == "06:45",
                   json.dumps(day28["meds"], ensure_ascii=False))
                day24 = [x for x in data["days"] if x["date"] == "2026-11-24"][0]
                ok("백업에 간식 필드 유지(호환)", day24["meals"].get("snack") == "귤", json.dumps(day24["meals"], ensure_ascii=False))
                ok("백업에 기분 이모티콘 포함", day28.get("mood") == "tired", str(day28.get("mood")))
                ok("백업에 기분 배열(moods)도 포함", day28.get("moods") == ["tired"],
                   json.dumps(day28.get("moods"), ensure_ascii=False))
                day27_ex = [x for x in data["days"] if x["date"] == "2026-11-27"][0]
                ok("예전 단일 기분도 배열(moods)로 내보냄", day27_ex.get("moods") == ["fire"]
                   and day27_ex.get("mood") == "fire", json.dumps(day27_ex.get("moods"), ensure_ascii=False))
                ok("백업에 사진 포함", any(p.get("dataUrl", "").startswith("data:image/jpeg") for p in day28["photos"]),
                   str(len(day28["photos"])) + "장")
                day27 = [x for x in data["days"] if x["date"] == "2026-11-27"][0]
                ok("백업에 계좌 현황 포함", day27["account"]["amount"] == "58,750,000", json.dumps(day27["account"], ensure_ascii=False)[:80])
                ok("백업에 자동 합산 표시 포함", day27["account"].get("amountAuto") is True,
                   json.dumps({k: day27["account"].get(k) for k in ("amount", "amountAuto", "amountManual")}, ensure_ascii=False))
                ok("백업에 퇴직연금·ISA 포함", day27["account"].get("pension") == "50,000,000" and day27["account"].get("isa") == "8,750,000",
                   json.dumps(day27["account"], ensure_ascii=False)[:120])
                ok("백업에 지수 포함", bool((day27["account"].get("index") or {}).get("kospi")),
                   json.dumps(day27["account"].get("index"), ensure_ascii=False)[:120])
                ok("백업에 옛 손익 필드 보존", "profit" in day27["account"], repr(day27["account"].get("profit")))
                ok("백업에 계좌 캐처 포함", len(day27["account"]["photos"]) == 1 and day27["account"]["photos"][0].get("dataUrl", "").startswith("data:"))
                months = data.get("months", [])
                nov = [m for m in months if m["month"] == "2026-11"]
                ok("백업에 월별 정산 포함", bool(nov) and any(i["amount"] == "4,120,000원" for i in nov[0]["items"]),
                   json.dumps([(i["title"], i["amount"]) for i in (nov[0]["items"] if nov else [])], ensure_ascii=False)[:120])
                ok("백업에 월별 사진 포함(예전 보관함)", any(len(i["photos"]) and i["photos"][0].get("dataUrl", "").startswith("data:")
                   for m in months for i in m.get("items", [])),
                   str([(m["month"], sum(len(i["photos"]) for i in m["items"])) for m in months]))
                memos = data.get("memos", [])
                nov_memo = [m for m in memos if m["month"] == "2026-11"]
                ok("백업에 월별 메모 배치 포함", bool(nov_memo) and len(nov_memo[0]["items"]) == 4
                   and all("x" in i and "y" in i and "w" in i and "h" in i for i in nov_memo[0]["items"]),
                   json.dumps([(i["type"], round(i["x"], 1), round(i["w"], 1)) for i in (nov_memo[0]["items"] if nov_memo else [])], ensure_ascii=False)[:160])
                ok("백업에 월별 메모 사진 포함", bool(nov_memo) and any(i.get("photo", {}).get("dataUrl", "").startswith("data:image") for i in nov_memo[0]["items"]))
                path.unlink()

                # 7) .ics 가져오기
                ics = ROOT / "tools" / "_test.ics"
                ics.write_text(
                    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
                    "BEGIN:VEVENT\r\nUID:t1\r\nDTSTART;TZID=Asia/Seoul:20261130T090000\r\n"
                    "SUMMARY:오후근무조\r\nEND:VEVENT\r\n"
                    "BEGIN:VEVENT\r\nUID:t2\r\nDTSTART;VALUE=DATE:20261201\r\nSUMMARY:휴무\r\nEND:VEVENT\r\n"
                    "END:VCALENDAR\r\n", encoding="utf-8")
                page.set_input_files("#icsInput", str(ics))
                page.wait_for_selector("#confirmModal:not(.hidden)")
                page.click("#confirmOk")
                page.wait_for_timeout(900)
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(300)
                page.click("#navNext")
                page.wait_for_timeout(600)
                week_list()
                shifts = page.eval_on_selector_all(".day-card .badge", "els => els.map(e => e.textContent)")
                ok(".ics 근무조 자동매칭", any("휴무" in s for s in shifts), ",".join(shifts))
                ics.unlink()

                # 8) 탭 전환 (일간↔주간↔월별 메모)
                week_list()
                # v1.4.1 — 일~토 주: 오늘(11.29 일)은 다음 주라, 샘플 기록 주(11.22~11.28)로 맞춰 본다
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-23')")
                page.wait_for_timeout(500)
                week_list()
                page.wait_for_selector(".day-card", timeout=8000)
                week_cards = page.eval_on_selector_all(".day-card", "els => els.length")
                ok("주간 7일 카드", week_cards == 7, str(week_cards))
                week_text = page.text_content("#weekView") or ""
                ok("주간 카드에 간식 없음", "간식" not in week_text)
                med_badge = page.eval_on_selector_all('.day-card[data-date="2026-11-28"] .badge.med', "els => els.map(e => e.textContent.trim())")
                ok("주간 카드 💊 시각 배지", bool(med_badge) and "06:45" in med_badge[0], str(med_badge))
                legacy_badge = page.eval_on_selector_all('.day-card[data-date="2026-11-23"] .badge.med', "els => els.map(e => e.textContent.trim())")
                ok("예전 3버튼 약 기록 호환", bool(legacy_badge) and "복용" in legacy_badge[0], str(legacy_badge))
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoView:not(.hidden)", timeout=5000)
                page.wait_for_selector("#memoCanvas", timeout=6000)
                ok("탭으로 월별 메모 열기", "월 메모" in (page.text_content("#viewTitle") or ""), page.text_content("#viewTitle"))
                ok("월간 달력 대신 캔버스만", page.locator("#monthView").count() == 0 and page.locator("#memoCanvas").count() == 1)

                # 9) 주간 카드 내용이 잘리지 않는지 (줄바꿈 허용 확인)
                week_list()
                page.click("#todayBtn")
                page.wait_for_selector(".day-card .dc-memo", timeout=8000)
                style = page.evaluate("() => { const el = document.querySelector('.dc-memo'); if(!el) return null; const cs = getComputedStyle(el); return cs.whiteSpace + '|' + cs.textOverflow; }")
                ok("주간 메모 잘림 없음", style and "pre-wrap" in style, str(style))

                # 9-1) v1.1.2 · 구글 계정 원터치 연결 영역
                page.click("#settingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                ok("구글 계정 연결 카드", page.is_visible("#googleConnect")
                   and (page.text_content("#googleState") or "").strip() in ("연결 안 됨", "연결됨"),
                   page.text_content("#googleState"))
                ok("구글 연결 버튼", (page.text_content("#googleConnect") or "").strip() in ("연결", "계정 변경"),
                   page.text_content("#googleConnect"))
                ok("허용 권한 안내", "캘린더" in (page.text_content("#googleScopes") or ""), page.text_content("#googleScopes"))
                ok("연결 해제 버튼 있음", page.is_visible("#googleDisconnect"))
                ok("미리보기에서는 앱 연결 안내", "미리보기" in (page.text_content("#googleEmail") or ""),
                   page.text_content("#googleEmail"))
                ok("고급(PKCE) 설정은 접힌 채로", page.evaluate("() => { const d = document.querySelector('details.adv'); return !!d && !d.open; }"))
                page.eval_on_selector("details.adv", "el => { el.open = true; }")
                page.wait_for_timeout(200)
                ok("드라이브 읽기 권한 버튼(고급)", page.is_visible("#googleAddRead"))
                ok("예전 방식 클라이언트 ID 칸 유지", page.is_visible("#driveClientId") and page.is_visible("#calClientId"))
                page.eval_on_selector("details.adv", "el => { el.open = false; }")
                page.eval_on_selector(".sect-google", "el => el.scrollIntoView({block: 'start'})")
                time.sleep(0.6)
                page.screenshot(path=str(SHOT / "preview_google.png"))
                print("· preview_google.png 저장 (구글 계정 연결)")
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(300)

                # 9-2) 계좌 캡처 OCR — 앱이 채우는 것과 같은 경로(applyOcrResult)
                week_list()
                click_day_card('2026-11-24')
                page.wait_for_timeout(600)
                ok("OCR 안내 문구", "앱(APK)" in (page.text_content("#accOcrState") or ""), page.text_content("#accOcrState"))
                ok("‘다시 읽기’ 버튼", page.is_visible("#accOcrRun"))
                page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-24', {
                    ok: true,
                    total:   { value: 58300000, raw: '58,300,000원', label: '총자산' },
                    pension: { value: 48100000, raw: '48,100,000원', label: '퇴직연금' },
                    isa:     { value: 8600000,  raw: '8,600,000원',  label: 'ISA' }
                  })""")
                page.wait_for_timeout(600)
                got = (page.input_value("#accAmount"), page.input_value("#accPension"), page.input_value("#accIsa"))
                ok("OCR 금액 자동 입력", got == ("58,300,000원", "48,100,000", "8,600,000"),
                   " / ".join(got))
                ok("OCR 첫 기록 표시", "첫 기록" in (page.text_content("#accDelta") or ""), page.text_content("#accDelta"))

                week_list()
                click_day_card('2026-11-25')
                page.wait_for_timeout(600)
                page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-25', {
                    ok: true, total: null,
                    pension: { value: 48300000, raw: '48,300,000원', label: '퇴직연금' },
                    isa:     { value: 8650000,  raw: '8,650,000원',  label: 'ISA' }
                  })""")
                page.wait_for_timeout(600)
                delta = page.text_content("#accDelta") or ""
                ok("OCR 금액으로 전날 대비 자동 계산", "▲ +250,000원" in delta, delta)
                ok("캡처에서 읽은 금액 표시", "캡처에서 읽은 금액" in (page.text_content("#accOcrState") or ""),
                   page.text_content("#accOcrState"))
                page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-25', {
                    ok: true, total: null,
                    pension: { value: 99999999, raw: '99,999,999원', label: '퇴직연금' }, isa: null
                  })""")
                page.wait_for_timeout(400)
                ok("이미 적은 칸은 덮어쓰지 않음", page.input_value("#accPension") == "48,300,000",
                   page.input_value("#accPension"))
                r = page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-23',
                    { ok: true, total: null, pension: null, isa: null })""")
                ok("금액이 없으면 아무 칸도 채우지 않음", bool(r) and not (r.get("filled") or []),
                   json.dumps(r, ensure_ascii=False))
                page.eval_on_selector("#accountCard", "el => el.scrollIntoView({block: 'start'})")
                time.sleep(0.5)
                page.screenshot(path=str(SHOT / "preview_account_ocr.png"))
                print("· preview_account_ocr.png 저장 (계좌 OCR 영역)")

                # 9-3) 퇴직연금·ISA 전용 캡처(📷)와, 항목을 모를 때의 선택 버튼
                week_list()
                click_day_card('2026-11-26')
                page.wait_for_timeout(800)
                ok("퇴직연금·ISA 전용 캡처 버튼", page.is_visible("#accShotPension") and page.is_visible("#accShotIsa"))
                before_amount = page.input_value("#accAmount")
                r = page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-26', {
                    ok: true, total: { value: 55500000, raw: '55,500,000', label: '' },
                    pension: null, isa: null,
                    candidates: [{ value: 55500000, raw: '55,500,000', label: '' }]
                  })""")
                ok("모호한 금액은 총액에 자동 입력 안 함",
                   not (r.get("filled") or []) and page.input_value("#accAmount") == "56,700,000",
                   json.dumps(r, ensure_ascii=False) + " | " + page.input_value("#accAmount"))
                ok("인식된 금액 안내", "55,500,000원" in (page.text_content("#accOcrState") or ""),
                   (page.text_content("#accOcrState") or "")[:90])
                ok("넣을 칸 선택 버튼 3개", page.is_visible('#accOcrPick [data-ocr-aim="pension"]')
                   and page.is_visible('#accOcrPick [data-ocr-aim="isa"]')
                   and page.is_visible('#accOcrPick [data-ocr-aim="total"]'))
                page.click('#accOcrPick [data-ocr-aim="isa"]')
                page.wait_for_timeout(900)
                ok("ISA에 넣기 → ISA 칸 입력", page.input_value("#accIsa") == "55,500,000", page.input_value("#accIsa"))
                ok("넣은 뒤 선택 버튼 사라짐", page.locator('#accOcrPick [data-ocr-aim="pension"]').count() == 0)
                # 11-26 합계 103,600,000 vs 11-25 56,950,000 → +46,650,000
                ok("넣은 뒤 전날 대비 재계산", "▲ +46,650,000원" in (page.text_content("#accDelta") or ""),
                   page.text_content("#accDelta"))

                # 퇴직연금 전용 캡처: 라벨이 없어도 그 칸에 바로 넣는다(이미 적힌 값도 교체)
                r = page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-26', {
                    ok: true, total: null, pension: null, isa: null,
                    candidates: [{ value: 48200000, raw: '48,200,000', label: '' }]
                  }, { aim: 'pension' })""")
                ok("전용 캡처는 퇴직연금 칸에 바로", page.input_value("#accPension") == "48,200,000",
                   page.input_value("#accPension"))

                # v1.3.6 — 캡처 전체(큰 총액 + 작은 수익금 줄)에서 총액을 고르는지
                #   앱(OCR)이 고른 total 을 먼저 쓴다 — 수익금(flagged)이 값으로 더 커도 총액 칸에는 총액이 들어간다
                page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-18', {
                    ok: true,
                    total: { value: 128340912, raw: '128,340,912', label: '', score: 48, support: 2 },
                    pension: null, isa: null,
                    candidates: [
                      { value: 128340912, raw: '128,340,912', label: '', score: 48, support: 2, flagged: false },
                      { value: 181560408, raw: '+ 181,560,408 (25.41%)', label: '', score: -20, support: 1, flagged: true }
                    ]
                  }, { aim: 'total' })""")
                page.wait_for_timeout(500)
                d18 = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-18')).account")
                ok("총액 캡처 — 수익금이 더 커도 앱이 고른 총액을 쓴다",
                   d18.get("amount") == "128,340,912원", json.dumps(d18, ensure_ascii=False)[:120])

                # 항목을 모르는 캡처도 ‘값이 가장 큰 숫자’가 아니라 앱이 고른 총액을 안내한다
                page.evaluate("""async () => await window.NurungjiTest.applyOcrToDay('2026-11-19', {
                    ok: true, total: { value: 128340912, raw: '128,340,912', label: '', score: 48, support: 2 },
                    pension: null, isa: null,
                    candidates: [
                      { value: 128340912, raw: '128,340,912', label: '', score: 48, support: 2, flagged: false },
                      { value: 181560408, raw: '+ 181,560,408 (25.41%)', label: '', score: -20, support: 1, flagged: true }
                    ]
                  })""")
                page.wait_for_timeout(500)
                d19 = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-19')).account")
                pending19 = ((d19.get("ocr") or {}).get("pending") or {})
                ok("모호한 캡처 — 수익금이 아니라 총액을 안내",
                   pending19.get("value") == 128340912, json.dumps(d19.get("ocr"), ensure_ascii=False)[:140])

                # 📷 버튼으로 실제 사진을 올리면 캡처 목록에 항목 라벨이 붙는다
                with page.expect_file_chooser() as fc:
                    page.click("#accShotIsa")
                fc.value.set_files(str(SHOT / "preview_weekly.png"))
                page.wait_for_timeout(1200)
                tags = page.eval_on_selector_all("#accPhotoGrid .thumb-tag", "els => els.map(e => e.textContent)")
                ok("캡처 목록에 ISA 라벨", "ISA" in tags, ",".join(tags) or "(없음)")

                # 9-4) 사진은 원본이 아니라 일반 이미지(긴 변 1080px · JPEG 0.78)로 저장
                from PIL import Image as _PILImage
                big = ROOT / "tools" / "_big_photo.jpg"
                _PILImage.new("RGB", (2400, 1800), (188, 142, 110)).save(big, quality=95)
                with page.expect_file_chooser() as fc:
                    page.click("#addPhoto")
                fc.value.set_files(str(big))
                page.wait_for_timeout(1500)
                meta = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-26'); const last = (d.photos || [])[d.photos.length - 1]; return last ? { w: last.w, h: last.h, n: d.photos.length } : null; }")
                ok("사진 긴 변 1080px로 축소 저장", bool(meta) and max(meta["w"], meta["h"]) == 1080,
                   json.dumps(meta, ensure_ascii=False))
                ok("사진 안내 문구(1080px)", "1080px" in (page.text_content(".photo-hint") or ""),
                   page.text_content(".photo-hint"))
                big.unlink(missing_ok=True)

                # 10) PDF 저장 — v1.1.5 부터 상단 버튼 대신 [백업] 화면 안에서
                page.evaluate("() => { window.__printed = false; window.print = () => { window.__printed = true; }; return true; }")
                ok("상단 PDF 저장 버튼 없음", page.locator("#pdfBtn").count() == 0)
                ok("상단 종이 다이어리 버튼", page.locator("#diaryBtn").count() == 1
                   and "다이어리" in (page.text_content("#diaryBtn") or ""), page.text_content("#diaryBtn"))
                page.click("#settingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                page.click("#pdfHere")
                page.wait_for_timeout(1200)
                ok("백업 화면에서 PDF 저장", page.evaluate("() => window.__printed === true"))

                # 10-1) 1년 다이어리 PDF 백업 (가로 A4 · 월별 메모 12장 + 주 52장 = 64장)
                # 점검 중 옮긴 자리를 보기 좋은 처음 배치로 되돌려 둔다
                page.evaluate("""async () => {
                    const rec = await window.NurungjiTest.getMemo('2026-11');
                    const photos = rec.items.filter(i => i.type === 'photo');
                    const pos = [[3, 4, 24], [31, 6, 26], [59, 3, 28]];
                    photos.forEach((it, k) => {
                      const w = (pos[k] || [60, 10, 20])[2];
                      it.x = (pos[k] || [60, 10, 20])[0]; it.y = (pos[k] || [60, 10, 20])[1];
                      it.w = w; it.h = w * (297 / 210) / (it.ar || 0.75); it.z = k + 1;
                    });
                    rec.items.filter(i => i.type === 'note').forEach((n, k) => {
                      n.x = 38; n.y = 56 + k * 20; n.w = 52; n.h = 20; n.z = 10 + k;
                    });
                    rec.note = '11월 관리비 218,400원 자동이체 · 급여 4,120,000원 입금';
                    await window.NurungjiTest.putMemo(rec);
                    await window.NurungjiTest.renderMemo();
                  }""")
                page.wait_for_timeout(900)
                page.click("#settingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                page.wait_for_timeout(700)
                ok("1년 PDF 연도 선택", page.is_visible("#pdfYear") and page.input_value("#pdfYear") == "2026",
                   page.input_value("#pdfYear"))
                label = (page.text_content("#pdfYearBtn") or "").strip()
                ok("1년 PDF 버튼 라벨(64장)", "1년 다이어리 PDF" in label and "64장" in label, label)
                ok("1년 PDF 안내 문구", "월별 메모 12장" in (page.text_content("#pdfYearNote") or "")
                   and "마지막 장" in (page.text_content("#pdfYearNote") or ""),
                   (page.text_content("#pdfYearNote") or "")[:120])
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(300)
                page.evaluate("() => document.body.classList.add('year-preview')")
                yr = page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
                ok("1년치 페이지 수(12+52=64)", yr.get("pages") == 64 and yr.get("months") == 12 and yr.get("weeks") == 52,
                   json.dumps({k: yr.get(k) for k in ("pages", "months", "weeks")}, ensure_ascii=False))
                ok("모든 연도 페이지 렌더", page.eval_on_selector_all(".year-page", "els => els.length") == 64)
                ok("1년 PDF 메모 장에도 ‘옮기기’ 문구 없음", page.evaluate("""() => {
                    const pages = [...document.querySelectorAll('.year-page.yp-memo')];
                    return pages.length === 12 && pages.every(p => !(p.innerText || '').includes('옮기기'));
                  }"""),
                   str(page.eval_on_selector_all(".year-page.yp-memo", "els => els.length")))
                order = yr.get("order") or []

                def weeks_before(m):
                    """○월 메모 장 바로 앞에 그 달 주간 장들이 몰려 있는지"""
                    i = order.index(f"memo-{m:02d}")
                    a = order.index(f"memo-{m - 1:02d}") if m > 1 else -1
                    return order[a + 1:i]

                blocks = [weeks_before(m) for m in range(1, 13)] if len(order) == 64 else []
                ok("달마다 주간 장들 → 마지막에 ○월 메모", bool(blocks) and order[-1] == "memo-12"
                   and order[0].startswith("week-")
                   and all(all(x.startswith("week-") for x in b) for b in blocks)
                   and all(4 <= len(b) <= 5 for b in blocks) and sum(len(b) for b in blocks) == 52,
                   ", ".join(f"{m}월:{len(b)}주" for m, b in zip(range(1, 13), blocks)) or "(규칙 위반)")
                # 메모 장 바로 앞 장이 그 달 주간 장인지 (장 안의 월 숫자로 확인)
                mm_ok, mm_detail = True, []
                for m in range(1, 13):
                    i = order.index(f"memo-{m:02d}")
                    prev = order[i - 1]
                    mn = page.eval_on_selector(f'.year-page[data-page="{prev}"] .yw-mnum', "e => e.textContent.trim()")
                    mm_detail.append(f"{m}월←{prev}({mn})")
                    if mn != str(m):
                        mm_ok = False
                ok("메모 장 앞은 그 달 주간 장", mm_ok, ", ".join(mm_detail))
                ok("달의 마지막 장이 ○월 메모", order[-1] == "memo-12" and order.count("memo-11") == 1,
                   ",".join(order[-3:]))
                ok("맨 첫 장이 1월 첫 주", order[0] == "week-01", ",".join(order[:3]))
                ok("주간 페이지 8칸(메모+7일)", page.eval_on_selector_all('.year-page[data-page="week-10"] .yw-cell', "els => els.length") == 8)
                ok("월 메모 페이지에 사진 3장", page.eval_on_selector_all('.year-page[data-page="memo-11"] .yq-photo', "els => els.length") == 3,
                   str(page.eval_on_selector_all('.year-page[data-page="memo-11"] .yq-photo', "els => els.length")))
                ok("월 메모 페이지에 글상자", page.eval_on_selector_all('.year-page[data-page="memo-11"] .yq-note', "els => els.length") >= 1)
                empty_page = page.eval_on_selector('.year-page[data-page="memo-03"]', "e => e.textContent")
                ok("빈 달은 ‘비어 있음’ 한 장", "3월 메모" in (empty_page or "") and "비어 있음" in (empty_page or ""), (empty_page or "")[:60])
                # 캔버스에서 놓은 자리·크기가 PDF 페이지에 그대로
                geom = page.evaluate("""() => {
                    const page = document.querySelector('.year-page[data-page=\"memo-11\"]');
                    const stage = page.querySelector('.yq-stage');
                    const img = page.querySelector('.yq-photo');
                    const s = stage.getBoundingClientRect(), r = img.getBoundingClientRect();
                    return { x: (r.x - s.x) / s.width * 100, y: (r.y - s.y) / s.height * 100,
                             w: r.width / s.width * 100, h: r.height / s.height * 100,
                             stageRatio: s.width / s.height };
                  }""")
                saved_items = page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")
                first_photo = [i for i in saved_items if i["type"] == "photo"][0]
                ok("PDF에 캔버스 위치 그대로", abs(geom["x"] - first_photo["x"]) < 0.8 and abs(geom["y"] - first_photo["y"]) < 0.8
                   and abs(geom["w"] - first_photo["w"]) < 0.8 and abs(geom["h"] - first_photo["h"]) < 0.8,
                   f"캔버스 {first_photo['x']:.1f},{first_photo['y']:.1f} {first_photo['w']:.1f}x{first_photo['h']:.1f} / PDF {geom['x']:.1f},{geom['y']:.1f} {geom['w']:.1f}x{geom['h']:.1f}")
                ok("PDF 메모 캔버스도 가로 A4 비율", abs(geom["stageRatio"] - 297 / 210) < 0.03, f"{geom['stageRatio']:.3f}")
                ok("가로 인쇄 규칙 적용", "landscape" in (page.text_content("#pageRule") or ""), page.text_content("#pageRule"))
                # v1.1.7 — PDF 날짜 칸의 식단은 점심·저녁만, 반드시 한 줄
                yw_meal = page.evaluate("""() => {
                    const out = [];
                    document.querySelectorAll('.year-page.yp-week .yw-meal').forEach(e => {
                      const cs = getComputedStyle(e);
                      const r = e.getBoundingClientRect();
                      out.push({ text: e.textContent, ws: cs.whiteSpace, ow: cs.overflow,
                                 fs: parseFloat(cs.fontSize), h: r.height, lines: Math.round(r.height / (parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.4)) });
                    });
                    return out;
                  }""")
                ok("PDF 식단 한 줄·점심·저녁만", bool(yw_meal) and all(
                    m["ws"] == "nowrap" and m["lines"] <= 1 and "아침" not in m["text"] and ("점심" in m["text"] or "저녁" in m["text"])
                    for m in yw_meal), json.dumps(yw_meal[:4], ensure_ascii=False)[:180])
                ok("PDF 날짜 칸에 기분 이모티콘", page.evaluate("() => document.querySelectorAll('.year-page.yp-week .yw-mood').length") >= 3,
                   str(page.evaluate("() => document.querySelectorAll('.year-page.yp-week .yw-mood').length")))
                ok("PDF에 장보기 없음", page.evaluate("() => document.querySelectorAll('.year-page .yw-shop').length") == 0)
                page.pdf(path=str(SHOT / "preview_year_print.pdf"), landscape=True,
                         print_background=True, prefer_css_page_size=True)
                pdf_ok = False
                try:
                    reader = PdfReader(str(SHOT / "preview_year_print.pdf"))
                    box = reader.pages[0].mediabox
                    pdf_ok = len(reader.pages) == 64 and float(box.width) > float(box.height)
                except Exception as e:  # noqa: BLE001
                    print("  PDF 확인 실패:", e)
                ok("1년 PDF 64쪽·가로 A4", pdf_ok)
                # 찍힌 PDF 안에서도 각 달 주간 장 다음에 그 달 결산 메모가 오는지
                try:
                    texts = [re.sub(r"[\x00-\x1f]", "", (p.extract_text() or "")).replace(" ", "") for p in reader.pages]
                    memo_pages = [(i, t) for i, t in enumerate(texts) if "WEEKLY" not in t and "MEMO" in t]
                    seq_ok = (len(memo_pages) == 12
                              and all(i > 0 and "WEEKLY" in texts[i - 1] and f"{m}월" in t
                                      for m, (i, t) in enumerate(memo_pages, start=1)))
                    ok("PDF 안에서도 ○월 메모가 달의 마지막", seq_ok,
                       ",".join(f"{m}월→{i + 1}쪽" for m, (i, _t) in enumerate(memo_pages, start=1)))
                except Exception as e:  # noqa: BLE001
                    ok("PDF 안에서도 ○월 메모가 달의 마지막", False, str(e)[:80])
                for name, sel in [("preview_year_month_memo.png", '.year-page[data-page="memo-11"]'),
                                  ("preview_year_week.png", '.year-page[data-page="week-47"]')]:
                    try:
                        page.locator(sel).first.screenshot(path=str(ROOT / name), timeout=8000)
                    except Exception as e:  # noqa: BLE001
                        print("  캡처 실패", name, str(e)[:80])
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.wait_for_timeout(300)

                # 12) v1.1.5 — 주간 다이어리 보기 · 자동 합산 · 사진 바로 삭제
                # 12-1) 다이어리 보기(기본) 구조
                week_diary()
                dbg = page.evaluate("() => window.NurungjiTest.weekDebug()")
                ok("주간 기본이 다이어리 보기", dbg.get("mode") == "diary" and dbg.get("hasGrid"), json.dumps(dbg, ensure_ascii=False))
                ok("다이어리 8칸(메모+7일)", page.eval_on_selector_all("#wdPage .wd-cell", "els => els.length") == 8,
                   str(page.eval_on_selector_all("#wdPage .wd-cell", "els => els.length")))
                wdays = page.eval_on_selector_all("#wdPage .wd-day", "els => els.map(e => e.dataset.date)")
                ok("일~토 7칸", wdays == [f"2026-11-{d}" for d in range(22, 29)], ",".join(wdays))

                # 12-1a) v1.3.6 — 여러 기분이 주간 날짜 칸 머리에 나란히 (칸이 넘치지 않게 4개 + +n)
                legacy = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-23'); return { moods: d.moods || [], mood: d.mood || '' }; }")
                ok("예전 단일 기분(mood)도 배열로 읽힘", legacy["moods"] == ["good"] and legacy["mood"] == "good",
                   json.dumps(legacy, ensure_ascii=False))
                page.evaluate("async () => await window.NurungjiTest.setMoodsToDay('2026-11-27', ['steamy','drink','walk','coffee','drive'])")
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-27')")
                page.wait_for_timeout(600)
                mo = page.text_content('#wdPage .wd-day[data-date="2026-11-27"] .wd-mood') or ""
                ok("주간 칸에 여러 기분 나란히(3개 + +2)",
                   "🔥" in mo and "🍺" in mo and "🚶" in mo and "+2" in mo and "☕" not in mo, mo)
                ok("기분 머리줄은 한 줄 높이 안", page.evaluate("""() => {
                    const h = document.querySelector('#wdPage .wd-day[data-date="2026-11-27"] .wd-dhead');
                    const cell = document.querySelector('#wdPage .wd-day[data-date="2026-11-27"]');
                    return !!h && h.getBoundingClientRect().height <= cell.getBoundingClientRect().height * 0.32;
                  }"""))
                ok("월 탭 13개(1~12+memo)", page.eval_on_selector_all("#wdPage .wd-tab", "els => els.length") == 13)
                ok("다이어리 머리에 기간·주차", "11.22" in (page.text_content("#wdPage .wd-range") or ""),
                   page.text_content("#wdPage .wd-range"))
                # v1.2.3 — 주간 메모 칸 아래 자금현황은 없앴다 (메모 공간을 넓게)
                ok("주간 메모 칸에 자금현황 없음",
                   page.locator("#wdPage .wd-fill .wd-acc, #wdPage .wd-fill .wd-accrow").count() == 0
                   and "자금현황" not in (page.text_content("#wdPage .wd-fill") or ""),
                   (page.text_content("#wdPage .wd-fill") or "")[:90])
                tail = page.evaluate("""() => {
                    const p = document.querySelector('#wdPage');
                    const body = document.querySelector('#wdPage .wd-day[data-date="2026-11-27"] .wd-dbody');
                    return { last: p.lastElementChild ? p.lastElementChild.className : '',
                             dayLast: body && body.lastElementChild ? body.lastElementChild.className : '' };
                  }""")
                ok("다이어리 맨 아래가 계좌 격자", tail["last"] == "wd-grid", json.dumps(tail, ensure_ascii=False))
                ok("날짜 칸 마지막 줄이 💰 자금현황", "wd-acc-line" in (tail["dayLast"] or ""), tail["dayLast"])
                acc_line = page.text_content('#wdPage .wd-day[data-date="2026-11-27"] .wd-acc-line') or ""
                ok("칸 안 코스피·퇴직연금·ISA 3칸 카드",
                   "코스피" in acc_line and "퇴직연금" in acc_line and "ISA" in acc_line, acc_line)
                acc3 = page.evaluate("""() => {
                    const el = document.querySelector('#wdPage .wd-day[data-date="2026-11-27"] .wd-acc-line');
                    const r = el.getBoundingClientRect();
                    const cards = Array.from(el.querySelectorAll('.accq-c'));
                    return { disp: getComputedStyle(el).display, n: cards.length, h: Math.round(r.height),
                             over: cards.map(c => Math.max(...['.accq-k', '.accq-v', '.accq-s'].map(s => {
                               const e = c.querySelector(s);
                               return e ? e.scrollWidth - e.clientWidth : 0; }))),
                             dark: cards.length === 3 && cards[2].classList.contains('dark'),
                             vfs: cards.map(c => c.querySelector('.accq-v') ? parseFloat(getComputedStyle(c.querySelector('.accq-v')).fontSize) : 0),
                             cells: cards.map(k => k.textContent) };
                  }""")
                # v1.3.11 — 주간 칸도 일간과 같은 3칸 박스 카드(이름·큰 수치·전일 대비). 글자 크기는 칸 폭에 맞춰 줄인다
                ok("주간 칸 자금현황도 3칸 카드 (v1.3.11)",
                   acc3["disp"] == "grid" and acc3["n"] == 3 and 20 <= acc3["h"] <= 60
                   and len(set(acc3["vfs"])) == 1 and acc3["dark"] and max(acc3["over"]) <= 0,
                   json.dumps(acc3, ensure_ascii=False))
                ok("다이어리 아래 다른 섹션 없음", page.is_hidden("#weekFoot"))

                # 12-1b) v1.1.7 — 세로 화면도 가로 종이 폭(900px)으로 그리고 좌우로 밀어 본다
                page.wait_for_timeout(300)
                por = page.evaluate("""() => {
                    const sc = document.querySelector('#wdScroll');
                    const pg = document.querySelector('#wdPage');
                    const b = pg.getBoundingClientRect();
                    const cells = Array.from(document.querySelectorAll('#wdPage .wd-day'));
                    const clipped = cells.filter(c => c.scrollHeight - c.clientHeight > 1).map(c => c.dataset.date);
                    const meals = Array.from(document.querySelectorAll('#wdPage .wd-meal')).map(e => {
                      const cs = getComputedStyle(e);
                      return { text: e.textContent, ws: cs.whiteSpace, h: e.getBoundingClientRect().height,
                               fs: parseFloat(cs.fontSize), ls: cs.letterSpacing };
                    });
                    const acts = document.querySelector('.topbar-actions');
                    const chips = Array.from(document.querySelectorAll('.topbar-actions .chip'));
                    const lastChip = chips[chips.length - 1].getBoundingClientRect();
                    return { vw: innerWidth, pageW: b.width, zoom: window.NurungjiTest.weekDebug().zoom,
                             overX: sc.scrollWidth - sc.clientWidth, clipped,
                             meals, moods: document.querySelectorAll('#wdPage .wd-mood').length,
                             shops: document.querySelectorAll('#wdPage .wd-shop, .shop-item').length,
                             actOver: acts.scrollWidth - acts.clientWidth, lastRight: lastChip.right, actRight: acts.getBoundingClientRect().right };
                  }""")
                ok("세로 화면 다이어리 종이 폭 880~920px", 880 <= por["pageW"] <= 920,
                   f"{por['pageW']:.0f}px")
                ok("세로 화면 다이어리 좌우로 밀어 보기", por["overX"] > 100, str(por["overX"]))
                ok("세로 화면 칸 내용 안 잘림", not por["clipped"], ",".join(por["clipped"]))
                ok("세로 화면 식단이 한 줄(점심·저녁)", por["meals"] and all(
                    m["ws"] == "nowrap" and m["h"] <= m["fs"] * 2 and ("점심" in m["text"] or "저녁" in m["text"]) and "아침" not in m["text"]
                    for m in por["meals"]), json.dumps(por["meals"], ensure_ascii=False)[:160])
                ok("다이어리에 기분 이모티콘 표시", por["moods"] >= 3, str(por["moods"]))
                ok("다이어리에 장보기 없음", por["shops"] == 0, str(por["shops"]))
                ok("세로 화면 상단 버튼 3개가 안 잘림", por["actOver"] <= 1 and por["lastRight"] <= por["actRight"] + 1,
                   f"over={por['actOver']} last={por['lastRight']:.0f} right={por['actRight']:.0f}")
                page.evaluate("() => document.querySelector('#toast').classList.add('hidden')")
                page.screenshot(path=str(SHOT / "preview_v117_portrait_diary.png"))
                print("· preview_v117_portrait_diary.png 저장 (세로 화면 가로 종이 다이어리)")
                page.evaluate("() => { const s = document.querySelector('#wdScroll'); s.scrollLeft = 250; }")
                page.wait_for_timeout(400)
                page.screenshot(path=str(SHOT / "preview_v117_portrait_days.png"))
                print("· preview_v117_portrait_days.png 저장 (세로 화면에서 옆으로 밀어 본 날짜 칸)")
                page.evaluate("() => { const s = document.querySelector('#wdScroll'); s.scrollLeft = 0; }")

                # 12-2) 목록 보기 ↔ 다이어리 보기
                page.click('#weekModeSeg [data-weekmode="list"]')
                page.wait_for_selector("#weekView .day-card", timeout=6000)
                page.wait_for_timeout(500)
                ok("목록 보기로 전환", page.is_visible("#weekView") and page.is_hidden("#weekDiary")
                   and page.locator(".day-card").count() == 7)
                page.click('#weekModeSeg [data-weekmode="diary"]')
                page.wait_for_selector("#wdPage .wd-grid", timeout=6000)
                page.wait_for_timeout(600)
                ok("다이어리 보기로 복귀", page.is_visible("#weekDiary") and page.is_hidden("#weekView"))

                # 12-3) 날짜 칸 → 일간 편집
                click_diary_day('2026-11-27')
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(500)
                ok("다이어리 날짜 칸 → 일간", "11월 27일" in (page.text_content("#viewTitle") or ""),
                   page.text_content("#viewTitle"))

                # 12-4) 상단 [📖 다이어리] — 어느 화면에서든 주간 다이어리로
                page.click("#diaryBtn")
                page.wait_for_selector("#wdPage .wd-grid", timeout=6000)
                ok("상단 다이어리 버튼", page.is_visible("#weekDiary")
                   and page.evaluate("() => window.NurungjiTest.weekDebug().mode") == "diary")

                # 12-5) 확대 · 가로 스크롤
                sw0 = page.eval_on_selector("#wdScroll", "e => e.scrollWidth")
                page.click("#wzIn")
                page.wait_for_timeout(700)
                z1 = page.evaluate("() => window.NurungjiTest.weekDebug().zoom")
                sw1 = page.eval_on_selector("#wdScroll", "e => e.scrollWidth")
                ok("확대 버튼으로 확대·가로 스크롤", z1 > 1.3 and sw1 > sw0, f"{z1} / {sw0}→{sw1}")
                page.screenshot(path=str(SHOT / "preview_weekly_diary_zoom.png"))
                print("· preview_weekly_diary_zoom.png 저장 (다이어리 확대)")
                page.click("#wzOut")
                page.wait_for_timeout(600)
                ok("축소하면 폭 맞춤", abs(page.evaluate("() => window.NurungjiTest.weekDebug().zoom") - 1) < 0.01)
                # 두 손가락 확대(핀치) — 터치 이벤트를 직접 보내 본다
                page.evaluate("""() => {
                    const el = document.querySelector('#wdScroll');
                    const mk = (id, x) => new Touch({ identifier: id, target: el, clientX: x, clientY: 300 });
                    const fire = (type, touches) => el.dispatchEvent(new TouchEvent(type, {
                      touches, targetTouches: touches, changedTouches: touches, bubbles: true, cancelable: true }));
                    fire('touchstart', [mk(1, 100), mk(2, 200)]);
                    fire('touchmove', [mk(1, 60), mk(2, 240)]);
                    fire('touchend', []);
                  }""")
                page.wait_for_timeout(600)
                zp = page.evaluate("() => window.NurungjiTest.weekDebug().zoom")
                ok("두 손가락으로 확대(핀치)", zp > 1.5, str(zp))
                for _ in range(3):
                    page.click("#wzOut")
                    page.wait_for_timeout(250)

                # 12-6) 퇴직연금 + ISA → 총 자산 자동 합산
                page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-20")
                page.wait_for_timeout(900)
                page.fill("#accPension", "10000000")
                page.wait_for_timeout(1000)
                ok("한 칸만 있으면 합산 안 함", page.input_value("#accAmount") == "", page.input_value("#accAmount"))
                page.fill("#accIsa", "2000000")
                page.wait_for_timeout(1200)
                ok("두 칸이 차면 총 자산 자동 합산", page.input_value("#accAmount") == "12,000,000", page.input_value("#accAmount"))
                ok("자동 합산 배지", page.is_visible("#accAutoBadge")
                   and "자동 합산됨" in (page.text_content("#accAutoBadge") or ""), page.text_content("#accAutoBadge"))
                dsum = page.text_content("#accDelta") or ""
                ok("합산 금액으로 전날 대비 계산", "12,000,000원" in dsum, dsum)
                page.eval_on_selector("#accountCard", "el => el.scrollIntoView({block: 'start'})")
                time.sleep(0.5)
                page.screenshot(path=str(SHOT / "preview_account_sum.png"))
                print("· preview_account_sum.png 저장 (자동 합산)")

                # 12-7) 직접 덮어쓴 총액은 유지, 다시 고치면 재합산, 합산 버튼
                page.fill("#accAmount", "15000000")
                page.wait_for_timeout(900)
                ok("직접 덮어쓴 총액 유지", page.input_value("#accAmount") == "15000000"
                   and page.is_hidden("#accAutoBadge"), page.input_value("#accAmount"))
                page.fill("#accPension", "11000000")
                page.wait_for_timeout(1200)
                ok("두 칸을 다시 고치면 다시 합산", page.input_value("#accAmount") == "13,000,000", page.input_value("#accAmount"))
                ok("다시 합산 배지", page.is_visible("#accAutoBadge"))
                page.fill("#accAmount", "99000000")
                page.wait_for_timeout(800)
                page.click("#accSumBtn")
                page.wait_for_timeout(1000)
                ok("합산 버튼으로 바로 맞추기", page.input_value("#accAmount") == "13,000,000", page.input_value("#accAmount"))

                # 12-8) 다이어리 칸에도 합산 금액이 자금현황으로 보인다
                week_diary()
                page.click("#navPrev")
                page.wait_for_timeout(900)
                cell_sum = page.text_content('#wdPage .wd-day[data-date="2026-11-20"] .wd-acc-line') or ""
                # v1.3.11 — 칸 자금현황이 3칸 카드라 퇴직연금·ISA 금액이 그대로 보인다
                ok("다이어리 칸에 합산 금액",
                   "11,000,000원" in cell_sum and "2,000,000원" in cell_sum, cell_sum)
                page.click("#todayBtn")
                page.wait_for_timeout(700)

                # 12-9) 사진 바로 삭제 — 썸네일 ✕ · 전체화면 🗑 · 메모 캔버스 ✕
                page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-28")
                page.wait_for_timeout(900)
                n0 = page.locator("#photoGrid .photo-thumb").count()
                ok("썸네일마다 ✕ 삭제 버튼", page.locator("#photoGrid .thumb-del").count() == n0 and n0 > 0, str(n0))
                page.click("#photoGrid .thumb-del")
                page.wait_for_timeout(1000)
                n1 = page.locator("#photoGrid .photo-thumb").count()
                ok("썸네일 ✕ 한 번에 삭제(확인창 없음)", n1 == n0 - 1 and page.is_hidden("#confirmModal"), f"{n0}→{n1}")
                ok("삭제 토스트에 되돌리기", "되돌리기" in (page.text_content("#toast") or ""), page.text_content("#toast"))
                page.click(".toast-undo")
                page.wait_for_timeout(1100)
                n2 = page.locator("#photoGrid .photo-thumb").count()
                ok("되돌리기로 복구", n2 == n0, f"{n1}→{n2}")
                page.click("#photoGrid .photo-thumb img")
                page.wait_for_selector("#lightbox:not(.hidden)", timeout=5000)
                page.click("#lbDelete")
                page.wait_for_timeout(1200)
                n3 = page.locator("#photoGrid .photo-thumb").count()
                ok("전체화면 🗑 즉시 삭제", n3 == n0 - 1, f"{n0}→{n3}")
                ok("🗑 누르면 전체화면이 바로 닫힘", page.is_hidden("#lightbox"))

                page.evaluate("async d => await window.NurungjiTest.goDay(d)", "2026-11-27")
                page.wait_for_timeout(900)
                a0 = page.locator("#accPhotoGrid .photo-thumb").count()
                ok("계좌 캡처 ✕ 버튼", page.locator("#accPhotoGrid .thumb-del").count() == a0 and a0 == 1, str(a0))
                page.click("#accPhotoGrid .thumb-del")
                page.wait_for_timeout(1000)
                ok("계좌 캡처 ✕ 즉시 삭제", page.locator("#accPhotoGrid .photo-thumb").count() == 0
                   and page.is_hidden("#confirmModal"))

                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoCanvas .mm-item", timeout=6000)
                page.wait_for_timeout(900)
                ok("페이지를 새로 열면 사진 배치는 꺼진 채 시작",
                   page.evaluate("() => window.NurungjiTest.memoDebug().photoMode") is False
                   and (page.text_content("#memoPhotoMode") or "").strip() == "🖼️ 사진 배치")
                memo_edit(True)          # ✕ · 편집은 배치 중에만
                m0 = page.locator("#memoCanvas .mm-item").count()
                ok("메모 사진 ✕ 버튼", page.locator("#memoCanvas .mm-del:visible").count() == 3, str(page.locator("#memoCanvas .mm-del:visible").count()))
                page.locator("#memoCanvas .mm-del").first.click()
                page.wait_for_timeout(1200)
                m1 = page.locator("#memoCanvas .mm-item").count()
                ok("메모 사진 ✕ 즉시 삭제", m1 == m0 - 1 and page.is_hidden("#confirmModal"), f"{m0}→{m1}")

                # 13) v1.1.6 — 배달의민족 주아체 · 가로 화면 다이어리
                # 13-1) 주아체 내장·적용 (본문 · 다이어리 · 1년 PDF 인쇄 페이지)
                ok("폰트 파일 내장", (ROOT / "app/src/main/assets/www/fonts/BMJUA_ttf.ttf").exists()
                   and (ROOT / "app/src/main/assets/www/fonts/BMJUA_ttf.ttf").stat().st_size > 500000,
                   str((ROOT / "app/src/main/assets/www/fonts/BMJUA_ttf.ttf").stat().st_size if (ROOT / "app/src/main/assets/www/fonts/BMJUA_ttf.ttf").exists() else 0))
                ok("주아체 로드", page.evaluate("() => document.fonts.check('16px BMJUA')"))
                body_font = page.evaluate("() => getComputedStyle(document.body).fontFamily") or ""
                ok("본문 글꼴이 주아체", body_font.startswith('"BMJUA"') or body_font.startswith("BMJUA"), body_font)
                yr_font = page.evaluate("""() => {
                    for (const r of document.styleSheets[0].cssRules) {
                      if (r.selectorText === '.year-page') return r.style.fontFamily || '';
                    }
                    return '';
                  }""")
                ok("1년 PDF 장 글꼴도 주아체", "BMJUA" in (yr_font or ""), yr_font)
                ok("빈 글자 문장부호는 다음 글꼴로 넘김(unicode-range)", page.evaluate("""() => {
                    for (const r of document.styleSheets[0].cssRules) {
                      const f = r.style;
                      if (f && (f.fontFamily || '').replace(/"/g, '') === 'BMJUA') {
                        const range = (f.cssText || '') + ' ' +
                          (f.getPropertyValue ? f.getPropertyValue('unicode-range') : '') + ' ' + (f.unicodeRange || '');
                        return /AC00/.test(range) && !/2000-201F/.test(range);
                      }
                    }
                    return false;
                  }"""))

                # 13-2) 가로 화면 — 폭은 꽉 채우고, 칸 높이는 내용만큼 + 세로 스크롤 (v1.1.7)
                # v1.4.1 — 일~토 주: 샘플 기록 주(11.22~11.28)를 확실히 연다
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-27')")
                page.wait_for_timeout(500)
                week_diary()
                page.set_viewport_size({"width": 915, "height": 412})
                page.wait_for_timeout(1200)
                land = page.evaluate("""() => {
                    const box = s => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect();
                      return { x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom }; };
                    const sc = document.querySelector('#wdScroll');
                    const grid = document.querySelector('#wdPage .wd-grid');
                    const cs = getComputedStyle(grid);
                    const cells = Array.from(document.querySelectorAll('#wdPage .wd-day'));
                    const clipped = cells.filter(c => c.scrollHeight - c.clientHeight > 1).map(c => c.dataset.date);
                    const meals = Array.from(document.querySelectorAll('#wdPage .wd-meal')).map(e => ({
                      text: e.textContent, ws: getComputedStyle(e).whiteSpace, h: e.getBoundingClientRect().height,
                      fs: parseFloat(getComputedStyle(e).fontSize) }));
                    return { vw: innerWidth, vh: innerHeight, bar: box('.topbar'), pg: box('#wdPage'),
                             overX: sc.scrollWidth - sc.clientWidth, overY: sc.scrollHeight - sc.clientHeight,
                             cols: cs.gridTemplateColumns.split(' ').filter(Boolean).length,
                             rows: cs.gridTemplateRows.split(' ').filter(Boolean).length,
                             minCellH: Math.min.apply(null, cells.map(c => c.getBoundingClientRect().height)),
                             clipped, meals,
                             shops: document.querySelectorAll('#wdPage .wd-shop, .shop-item').length };
                  }""")
                ok("가로 화면 상단 바가 한 줄", land["bar"]["h"] <= 70, f"{land['bar']['h']:.0f}px")
                ok("가로 화면에서 종이가 화면 폭을 채움", land["pg"]["w"] >= land["vw"] * 0.9,
                   f"{land['pg']['w']:.0f}/{land['vw']}")
                ok("가로 화면 좌우 스크롤 없음", land["overX"] <= 1, f"{land['overX']}")
                ok("가로 화면 날짜 칸 높이 충분(180px 이상)", land["minCellH"] >= 180, f"{land['minCellH']:.0f}px")
                ok("가로 화면 칸 내용 안 잘림", not land["clipped"], ",".join(land["clipped"]))
                ok("가로 화면은 세로로 스크롤해 다 보기", land["overY"] >= 0, f"{land['overY']}")
                ok("가로 화면 식단이 한 줄", land["meals"] and all(m["ws"] == "nowrap" and m["h"] <= m["fs"] * 2
                    and "아침" not in m["text"] for m in land["meals"]), json.dumps(land["meals"], ensure_ascii=False)[:160])
                ok("가로 화면 장보기 없음", land["shops"] == 0, str(land["shops"]))
                ok("가로 화면 4열 × 2행 유지", land["cols"] == 4 and land["rows"] == 2, f"{land['cols']}x{land['rows']}")
                ok("가로 화면 8칸 그대로", page.eval_on_selector_all("#wdPage .wd-cell", "els => els.length") == 8)
                page.evaluate("() => document.querySelector('#toast').classList.add('hidden')")
                page.screenshot(path=str(SHOT / "preview_v117_landscape_diary.png"))
                print("· preview_v117_landscape_diary.png 저장 (가로 화면 다이어리 보기)")
                page.evaluate("() => { const s = document.querySelector('#wdScroll'); s.scrollTop = s.scrollHeight; }")
                page.wait_for_timeout(500)
                page.screenshot(path=str(SHOT / "preview_v117_landscape_bottom.png"))
                print("· preview_v117_landscape_bottom.png 저장 (가로 화면 아래로 스크롤)")
                page.evaluate("() => { const s = document.querySelector('#wdScroll'); s.scrollTop = 0; }")
                # 회전해도 그 날 날짜 칸을 눌러 일간으로 갈 수 있다
                click_diary_day('2026-11-27')
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                ok("가로 화면에서 날짜 칸 탭 → 일간", "11월 27일" in (page.text_content("#viewTitle") or ""),
                   page.text_content("#viewTitle"))
                # 월별 메모도 세로 폭 제한 없이
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(800)
                memo_w = page.evaluate("() => document.querySelector('#memoStage').getBoundingClientRect().width")
                ok("가로 화면 월별 메모도 폭을 채움", memo_w >= 840, f"{memo_w:.0f}")
                page.screenshot(path=str(SHOT / "preview_landscape_memo.png"))
                print("· preview_landscape_memo.png 저장 (가로 화면 월별 메모)")
                # 다시 세로로 돌리면 세로 배치로 돌아온다 (확대 배율 다시 맞춤)
                page.set_viewport_size({"width": 412, "height": 915})
                page.wait_for_timeout(1200)
                week_diary()
                page.wait_for_timeout(600)
                back = page.evaluate("""() => {
                    const p = document.querySelector('#wdPage').getBoundingClientRect();
                    const sc = document.querySelector('#wdScroll');
                    return { w: p.width, overX: sc.scrollWidth - sc.clientWidth };
                  }""")
                ok("세로로 돌리면 다시 가로 종이(900px)로", 880 <= back["w"] <= 920 and back["overX"] > 100, f"{back['w']:.0f}px / {back['overX']}")

                # ── 13-B) v1.1.8 — 월별 메모 글상자도 끌어서 옮긴다 (사용자 제보 수정) ──
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(800)
                memo_edit(True)
                note_ids = page.evaluate("() => (window.NurungjiTest.memoDebug().rec.items || []).filter(i => i.type === 'note').map(i => i.id)")

                def note_rect(nid):
                    page.evaluate("""(id) => {
                        const el = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"]');
                        if (el) el.scrollIntoView({ block: 'center', inline: 'center' });
                      }""", nid)
                    page.wait_for_timeout(320)
                    return page.evaluate("""(id) => {
                        const el = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"]');
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        return { x: r.x, y: r.y, w: r.width, h: r.height };
                      }""", nid)

                def note_item(nid):
                    return page.evaluate("() => (window.NurungjiTest.memoDebug().rec.items || []).find(i => i.id === %r)" % nid)

                def touch_drag(sx, sy, dx, dy, steps=6):
                    return page.evaluate("""(a) => {
                        const el = document.elementFromPoint(a.sx, a.sy);
                        if (!el) return 'none';
                        const mk = (type, x, y) => new PointerEvent(type, {
                          bubbles: true, cancelable: true, composed: true,
                          pointerType: 'touch', pointerId: 7, isPrimary: true,
                          button: 0, buttons: type === 'pointerup' ? 0 : 1, clientX: x, clientY: y
                        });
                        el.dispatchEvent(mk('pointerdown', a.sx, a.sy));
                        for (let i = 1; i <= a.steps; i++) {
                          window.dispatchEvent(mk('pointermove', a.sx + a.dx * i / a.steps, a.sy + a.dy * i / a.steps));
                        }
                        window.dispatchEvent(mk('pointerup', a.sx + a.dx, a.sy + a.dy));
                        return (el.className || '') + '|' + el.tagName;
                      }""", {"sx": sx, "sy": sy, "dx": dx, "dy": dy, "steps": steps})

                ok("월별 메모에 글상자 있음", bool(note_ids), json.dumps(note_ids, ensure_ascii=False))
                if note_ids:
                    nid = note_ids[0]
                    page.wait_for_timeout(400)
                    # v1.2.0 — 글상자 위 ‘⠿ 옮기기’ 띠를 없앴다. 상자 안에는 글자와 크기 핸들만 남는다.
                    grip_info = page.evaluate("""(id) => {
                        const it = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"]');
                        if (!it) return null;
                        return {
                          hasGrip: !!it.querySelector('.mm-note-grip'),
                          hasEdit: !!it.querySelector('.mg-edit'),
                          text: it.innerText || '',
                          parts: Array.from(it.children).map(c => c.className || c.tagName)
                        };
                      }""", nid)
                    ok("글상자에 ‘옮기기’ 띠 없음", bool(grip_info) and not grip_info["hasGrip"] and not grip_info["hasEdit"]
                       and "옮기기" not in grip_info["text"], json.dumps(grip_info, ensure_ascii=False))
                    canvas_text = page.evaluate("() => document.getElementById('memoCanvas').innerText")
                    ok("월별 메모 화면에 ‘옮기기’ 글자 없음", "옮기기" not in (canvas_text or ""),
                       (canvas_text or "")[:120].replace("\n", " "))
                    # 글자 영역을 손가락으로 그으면 글자 선택 대신 글상자가 움직인다
                    #    v1.2.1 — 선택되지 않은 글상자는 먼저 골라야 한다 (첫 톡은 선택만)
                    page.evaluate("() => window.NurungjiTest.memoSelect(null)")
                    page.wait_for_timeout(200)
                    page.click('#memoCanvas .mm-item[data-id="%s"] .mm-note-text' % nid)
                    page.wait_for_timeout(300)
                    ok("글상자 첫 톡은 선택만", page.evaluate("() => window.NurungjiTest.memoDebug().sel") == nid,
                       str(page.evaluate("() => window.NurungjiTest.memoDebug().sel")))
                    before_note = note_rect(nid)
                    page.wait_for_timeout(400)
                    before_note = note_rect(nid)
                    page.wait_for_timeout(250)
                    before_item = note_item(nid)
                    hit = touch_drag(before_note["x"] + before_note["w"] * 0.5,
                                     before_note["y"] + before_note["h"] * 0.62, 55, 38)
                    page.wait_for_timeout(700)
                    after_item = note_item(nid)
                    after_note = note_rect(nid)
                    ok("글자 영역을 그으면 글상자가 옮겨짐", "mm-note-text" in hit
                       and after_item["x"] > before_item["x"] + 1 and after_item["y"] > before_item["y"] + 1,
                       f"건드린 곳 {hit} / x {before_item['x']:.1f}→{after_item['x']:.1f} y {before_item['y']:.1f}→{after_item['y']:.1f}")
                    moved_px = (after_note["x"] - before_note["x"], after_note["y"] - before_note["y"])
                    ok("글상자 화면 위치도 같이 움직임", moved_px[0] > 20 and moved_px[1] > 10,
                       f"{moved_px[0]:.0f},{moved_px[1]:.0f}px")
                    page.screenshot(path=str(SHOT / "preview_v120_memo_note.png"))
                    print("· preview_v120_memo_note.png 저장 (월별 메모 글상자 — 옮기기 띠 없음)")
                    # 모서리 손잡이로 크기 조절 (앞의 끌기로 이미 선택된 상태)
                    hrect = page.evaluate("""(id) => {
                        const h = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"] .mm-handle');
                        if (!h) return null;
                        const cs = getComputedStyle(h);
                        if (cs.display === 'none') return null;
                        const r = h.getBoundingClientRect();
                        return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
                      }""", nid)
                    before3 = note_item(nid)
                    if hrect:
                        touch_drag(hrect["x"], hrect["y"], 30, 24)
                        page.wait_for_timeout(700)
                    after3 = note_item(nid)
                    ok("글상자 크기 조절도 됨", bool(hrect) and (after3["w"] > before3["w"] + 1 or after3["h"] > before3["h"] + 1),
                       f"w {before3['w']:.1f}→{after3['w']:.1f} h {before3['h']:.1f}→{after3['h']:.1f}")
                    # 저장되었는지 (캔버스 메모는 디바운스 뒤 IndexedDB로)
                    saved_note = page.evaluate("async (id) => { const m = await window.NurungjiTest.getMemo('2026-11'); const it = (m.items || []).find(i => i.id === id); return it ? { x: it.x, y: it.y, w: it.w, h: it.h, text: it.text } : null; }", nid)
                    ok("옮긴 글상자 자리가 저장됨", bool(saved_note) and abs(saved_note["x"] - after3["x"]) < 0.6
                       and abs(saved_note["w"] - after3["w"]) < 0.6, json.dumps(saved_note, ensure_ascii=False)[:140])
                    # 톡(움직임 없음)은 글자 고치기
                    tr = note_rect(nid)
                    page.wait_for_timeout(300)
                    tr = note_rect(nid)
                    page.mouse.click(tr["x"] + tr["w"] * 0.5, tr["y"] + tr["h"] * 0.7)
                    page.wait_for_timeout(400)
                    focus_id = page.evaluate("() => { const a = document.activeElement; const it = a && a.closest ? a.closest('.mm-item') : null; return it ? it.dataset.id : null; }")
                    ok("글상자를 톡 누르면 글자 고치기(포커스)", focus_id == nid, str(focus_id))
                    ok("글자 고치기로 들어가도 화면 그대로", page.evaluate("() => window.NurungjiTest.debugState().view") == "memo",
                       str(page.evaluate("() => window.NurungjiTest.debugState()")))
                    page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
                    page.wait_for_timeout(200)
                    # 옮기기 띠가 없어진 대신, 선택한 글상자는 툴바 ‘✎ 글자 고치기’로도 바로 고친다
                    page.click('#memoCanvas .mm-item[data-id="%s"]' % nid)
                    page.wait_for_timeout(300)
                    ok("선택한 글상자는 툴바 글자 고치기 활성", not page.is_disabled("#mmEdit"),
                       page.get_attribute("#mmEdit", "disabled") or "enabled")
                    page.click("#mmEdit")
                    page.wait_for_timeout(350)
                    focus_edit = page.evaluate("() => { const a = document.activeElement; const it = a && a.closest ? a.closest('.mm-item') : null; return it ? it.dataset.id : null; }")
                    ok("툴바 ‘✎ 글자 고치기’로 글자 편집", focus_edit == nid, str(focus_edit))
                    page.evaluate("() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); }")
                    page.wait_for_timeout(200)
                    ok("글자 고치기 뒤에도 월별 메모 화면", page.evaluate("() => window.NurungjiTest.debugState().view") == "memo",
                       str(page.evaluate("() => window.NurungjiTest.debugState()")))
                page.click('.tab[data-view="week"]')
                page.wait_for_timeout(400)

                # ── 13-C) 다이어리 보기 흐름 (v1.4.1 — 주간 → 다음 달 첫 주, ○월 메모는 월별 메모 탭) ──
                week_diary()
                page.wait_for_timeout(600)
                ok("주간 장에 월 색인 탭 13개", page.locator("#wdPage .wd-tab").count() == 13,
                   str(page.locator("#wdPage .wd-tab").count()))
                # 그 달 마지막 주 다음은 다음 달 첫 주 (월 메모 장을 끼워 넣지 않는다 — v1.4.1)
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-23')")
                page.wait_for_timeout(500)
                page.click("#navNext")
                page.wait_for_timeout(600)
                nxt = page.evaluate("() => window.NurungjiTest.weekDebug()")
                nrange = page.text_content("#wdPage .wd-range") or ""
                ok("그 달 마지막 주 다음은 다음 달 첫 주", nxt.get("page") == "week" and "11.29" in nrange and "12.05" in nrange,
                   json.dumps({"page": nxt.get("page"), "range": nrange}, ensure_ascii=False))
                # ○월 메모 장은 상단 ‘월별 메모’와 같은 내용 — 점검용 API 로 열어 장 모양을 본다
                page.evaluate("async () => { await window.NurungjiTest.goDiaryMemo(2026, 11); }")
                page.wait_for_timeout(700)
                memo_dbg = page.evaluate("() => window.NurungjiTest.weekDebug()")
                ok("○월 메모 장 열림", memo_dbg.get("page") == "memo" and memo_dbg.get("hasMemoStage")
                   and memo_dbg.get("diaryMonth") == "2026-11",
                   json.dumps({k: memo_dbg.get(k) for k in ("page", "diaryMonth", "hasMemoStage")}, ensure_ascii=False))
                ok("메모 장 머리글", "11월 메모" in (page.text_content("#viewTitle") or ""),
                   (page.text_content("#viewTitle") or "") + " / " + (page.text_content("#viewRange") or ""))
                ok("메모 장에서는 상단 탭도 월별 메모", page.evaluate("() => Array.from(document.querySelectorAll('.tab.on')).map(t => t.dataset.view)") == ["memo"],
                   str(page.evaluate("() => Array.from(document.querySelectorAll('.tab.on')).map(t => t.dataset.view)")))
                ok("메모 장에서는 주간 도구(다이어리/목록·확대) 숨김",
                   page.is_hidden("#weekModeSeg") or page.evaluate("() => document.querySelector('#weekBar').classList.contains('hidden')"),
                   page.get_attribute("#weekBar", "class") or "")
                ok("다이어리 메모 장에 ‘옮기기’ 문구 없음", "옮기기" not in (page.text_content("#wdPage") or ""),
                   (page.text_content("#wdPage") or "")[:100].replace("\n", " "))
                stage_ratio = page.evaluate("() => { const r = document.querySelector('#wmsStage').getBoundingClientRect(); return r.width / r.height; }")
                ok("메모 장이 가로 A4 비율(297:210)", abs(stage_ratio - 297 / 210) < 0.04, f"{stage_ratio:.3f}")
                app_geom = page.evaluate("""() => {
                    const s = document.querySelector('#wmsStage').getBoundingClientRect();
                    return [...document.querySelectorAll('#wmsStage .wms-item')].map(e => {
                      const r = e.getBoundingClientRect();
                      return { x: (r.x - s.x) / s.width * 100, y: (r.y - s.y) / s.height * 100,
                               w: r.width / s.width * 100, h: r.height / s.height * 100,
                               photo: e.classList.contains('wms-photo') };
                    }).sort((a, b) => a.x - b.x);
                  }""")
                rec_geom = page.evaluate("""async () => {
                    const rec = await window.NurungjiTest.getMemo('2026-11');
                    return (rec.items || []).map(i => ({ x: i.x, y: i.y, w: i.w, h: i.h, photo: i.type === 'photo' }))
                      .sort((a, b) => a.x - b.x);
                  }""")
                ok("메모 장에 캔버스 사진·글상자가 같은 자리로", len(app_geom) == len(rec_geom) and len(app_geom) >= 3
                   and all(abs(a["x"] - b["x"]) < 0.8 and abs(a["y"] - b["y"]) < 0.8
                           and abs(a["w"] - b["w"]) < 0.8 and abs(a["h"] - b["h"]) < 0.8
                           for a, b in zip(app_geom, rec_geom)),
                   f"장 {len(app_geom)}개 / 캔버스 {len(rec_geom)}개 " + json.dumps(app_geom[:2], ensure_ascii=False))
                page.screenshot(path=str(SHOT / "preview_v118_diary_memo.png"))
                print("· preview_v118_diary_memo.png 저장 (다이어리 보기의 ○월 메모 장)")
                # 메모 장 다음은 다음 달 첫 주
                page.click("#navNext")
                page.wait_for_timeout(600)
                nxt = page.evaluate("() => window.NurungjiTest.weekDebug()")
                nrange = page.text_content("#wdPage .wd-range") or ""
                ok("메모 장 다음은 다음 달 첫 주", nxt.get("page") == "week" and "12.05" in nrange,
                   json.dumps({"page": nxt.get("page"), "range": nrange}, ensure_ascii=False))
                # 메모 장에서 되돌아오면 그 달 마지막 주
                page.evaluate("async () => { await window.NurungjiTest.goDiaryMemo(2026, 11); }")
                page.wait_for_timeout(600)
                prev_dbg = page.evaluate("() => window.NurungjiTest.weekDebug()")
                page.click("#navPrev")
                page.wait_for_timeout(600)
                back_dbg = page.evaluate("() => window.NurungjiTest.weekDebug()")
                ok("메모 장에서 뒤로 → 그 달 마지막 주", prev_dbg.get("page") == "memo" and back_dbg.get("page") == "week"
                   and "11.22" in (page.text_content("#wdPage .wd-range") or ""),
                   (page.text_content("#wdPage .wd-range") or ""))
                # 월 색인 — 3월 첫 주로, memo 색인은 상단 월별 메모 화면으로 (v1.4.1)
                page.click('#wdPage .wd-tab[data-m="3"]')
                page.wait_for_timeout(700)
                march = page.evaluate("() => window.NurungjiTest.weekDebug()")
                ok("월 색인 3 → 3월 첫 주", march.get("page") == "week" and "3." in (page.text_content("#wdPage .wd-range") or ""),
                   (page.text_content("#wdPage .wd-range") or "") + json.dumps(march.get("page"), ensure_ascii=False))
                page.click('#wdPage .wd-tab[data-m="memo"]')
                page.wait_for_timeout(700)
                memo_march = page.evaluate("() => ({ view: window.NurungjiTest.debugState().view, month: window.NurungjiTest.memoDebug().month, on: Array.from(document.querySelectorAll('.tab.on')).map(t => t.dataset.view) })")
                ok("memo 색인 → 월별 메모 화면(3월)", memo_march.get("view") == "memo" and memo_march.get("month") == "2026-03"
                   and memo_march.get("on") == ["memo"],
                   json.dumps(memo_march, ensure_ascii=False))
                page.evaluate("async () => { await window.NurungjiTest.goDiaryMemo(2026, 3); }")
                page.wait_for_timeout(700)
                ok("빈 달 메모 장은 비어 있음 안내", "비어 있음" in (page.text_content("#wmsStage") or ""),
                   (page.text_content("#wmsStage") or "")[:60])
                page.click("#wmsEdit")
                page.wait_for_timeout(800)
                ok("메모 장에서 ‘이 달 메모 고치기’ → 월별 메모", page.evaluate("() => window.NurungjiTest.debugState().view") == "memo"
                   and page.evaluate("() => window.NurungjiTest.memoDebug().month") == "2026-03",
                   str(page.evaluate("() => window.NurungjiTest.memoDebug().month")))
                page.click("#todayBtn")
                page.wait_for_timeout(700)
                week_diary()
                page.wait_for_timeout(500)

                # ── 14) v1.1.8 — 날짜 칸 사진 크기·위치 배치 · PDF 그대로 · 한 달 PDF ──
                # v1.4.1 — 일~토 주라 검사에 쓰는 11.23~11.27 주를 확실히 맞춘다
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-23')")
                page.wait_for_timeout(500)
                week_diary()
                page.wait_for_timeout(600)
                ok("사진 배치 토글 버튼", page.locator("#wzPhoto").count() == 1
                   and (page.get_attribute("#wzPhoto", "aria-pressed") or "") == "false",
                   str(page.locator("#wzPhoto").count()))

                def photo_mode(on):
                    cur = (page.get_attribute("#wzPhoto", "aria-pressed") or "") == "true"
                    if cur != on:
                        # v1.4.1 — ○월 메모 장에서는 확대·사진 배치 줄을 숨기므로 API 로 켜고 끈다
                        page.evaluate("(v) => window.NurungjiTest.setPhotoMode(v)", bool(on))
                        page.wait_for_timeout(350)

                def photo_box(pid):
                    return page.evaluate("""(a) => {
                        const el = document.querySelector('#wdPage .wd-ph[data-pid="' + a.pid + '"]');
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        const layer = el.closest('.wd-phlayer').getBoundingClientRect();
                        return { x: r.x, y: r.y, w: r.width, h: r.height,
                                 rx: r.x - layer.x, ry: r.y - layer.y,      // 칸 기준 위치 — 종이가 통째로 밀려도 영향 없음
                                 px: (r.x - layer.x) / layer.width * 100, py: (r.y - layer.y) / layer.height * 100,
                                 pw: r.width / layer.width * 100,
                                 free: el.classList.contains('ph-free') };
                      }""", {"pid": pid})

                def stored_layout(date, idx=0):
                    return page.evaluate("""async (a) => {
                        const d = await window.NurungjiTest.getDay(a.date);
                        const p = (d.photos || [])[a.idx];
                        return p ? (p.layout || null) : null;
                      }""", {"date": date, "idx": idx})

                def focus_photo(pid):
                    # 안내 토스트가 칸 위를 덮고 있으면 탭이 토스트에 먹히므로 잠시 감춘다
                    page.evaluate("() => { const t = document.querySelector('#toast'); if (t) t.classList.add('hidden'); }")
                    page.evaluate("""(a) => {
                        const el = document.querySelector('#wdPage .wd-ph[data-pid="' + a.pid + '"]');
                        if (el) el.scrollIntoView({ block: 'center', inline: 'center' });
                      }""", {"pid": pid})
                    page.wait_for_timeout(320)

                def tap_photo(pid):
                    focus_photo(pid)
                    b = photo_box(pid)
                    page.mouse.click(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
                    page.wait_for_timeout(300)

                def drag_photo(pid, dx, dy):
                    focus_photo(pid)
                    b = photo_box(pid)
                    sx, sy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
                    page.mouse.move(sx, sy)
                    page.mouse.down()
                    page.mouse.move(sx + dx / 2, sy + dy / 2, steps=8)
                    page.mouse.move(sx + dx, sy + dy, steps=8)
                    page.mouse.up()
                    page.wait_for_timeout(500)

                # 14-1) 자리를 정하지 않은 사진의 기본 배치가 예전(26×20)보다 잘 보인다
                base_photo = page.evaluate("""() => {
                    const el = document.querySelector('#wdPage .wd-ph');
                    if (!el) return null;
                    const r = el.querySelector('img').getBoundingClientRect();
                    return { w: Math.round(r.width), h: Math.round(r.height),
                             n: document.querySelectorAll('#wdPage .wd-ph').length };
                  }""")
                # v1.3.4 — 종이 전체를 화면 폭에 맞춰 배율로 그리므로 픽셀 대신 ‘칸 폭 대비’로 본다.
                #   예전(칸 216px 에 26×20px) = 칸 폭의 12% · 높이의 11% 이상
                cell_w = page.evaluate("() => document.querySelector('#wdPage .wd-day').getBoundingClientRect().width")
                ok("기본 사진이 예전(26×20)보다 큼",
                   bool(base_photo) and base_photo["w"] >= cell_w * 0.12 and base_photo["h"] >= cell_w * 0.085,
                   json.dumps(base_photo, ensure_ascii=False) + f" · 칸 폭 {cell_w:.0f}px")

                # 14-2) 사진 배치 모드
                photo_mode(True)
                ok("사진 배치 모드 진입", page.eval_on_selector("#weekDiary", "e => e.classList.contains('photo-mode')")
                   and page.is_visible("#wdPhotoBar") and (page.get_attribute("#wzPhoto", "aria-pressed") or "") == "true",
                   page.eval_on_selector("#weekDiary", "e => e.className"))
                ok("배치 모드 안내 문구", "선택한 뒤 끌어" in (page.text_content("#wdHint") or ""),
                   (page.text_content("#wdHint") or "")[:60])
                if not page.locator('#wdPage .wd-day[data-date="2026-11-25"]').count():
                    page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-25')")
                    page.wait_for_timeout(500)
                    photo_mode(True)
                page.click('#wdPage .wd-day[data-date="2026-11-25"] .wd-dhead')
                page.wait_for_timeout(400)
                ok("배치 중 날짜 칸을 눌러도 일간으로 안 감",
                   page.evaluate("() => window.NurungjiTest.debugState().view") == "week",
                   str(page.evaluate("() => window.NurungjiTest.debugState()")))

                # 14-3) 사진 끌어 옮기기 → 저장 → 다시 그려도 그 자리
                #      v1.2.1 — 미선택 사진은 먼저 선택만 되고 움직이지 않는다 (건드리면 툭 밀리던 문제)
                pid0 = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-23')).photos[0].id")
                page.evaluate("() => window.NurungjiTest.setPhotoMode(false)")
                page.wait_for_timeout(200)
                photo_mode(True)
                ok("배치 모드를 다시 켜면 선택 없음", page.evaluate("() => window.NurungjiTest.photoDebug().sel") is None,
                   json.dumps(page.evaluate("() => window.NurungjiTest.photoDebug().sel"), ensure_ascii=False))
                before = photo_box(pid0)
                drag_photo(pid0, 20, 0)
                untouched = photo_box(pid0)
                sel_n = page.evaluate("() => window.NurungjiTest.photoDebug().sel")
                ok("날짜 칸 미선택 사진 20px 드래그 — 자리 그대로",
                   abs(untouched["rx"] - before["rx"]) < 0.6 and abs(untouched["ry"] - before["ry"]) < 0.6,
                   f"{before['rx']:.1f},{before['ry']:.1f} → {untouched['rx']:.1f},{untouched['ry']:.1f}")
                ok("날짜 칸 미선택 사진은 선택만",
                   bool(sel_n) and sel_n.get("pid") == pid0 and sel_n.get("date") == "2026-11-23",
                   json.dumps(sel_n, ensure_ascii=False))
                ok("20px 끌기로는 자리가 저장되지 않음", stored_layout("2026-11-23", 0) is None,
                   json.dumps(stored_layout("2026-11-23", 0), ensure_ascii=False))
                # 선택된 사진을 다시 끌면 그때 정확히 옮겨진다
                drag_photo(pid0, 46, 34)
                after = photo_box(pid0)
                lay = stored_layout("2026-11-23", 0)
                ok("사진 선택", page.evaluate("() => window.NurungjiTest.photoDebug().sel") is not None,
                   json.dumps(page.evaluate("() => window.NurungjiTest.photoDebug().sel"), ensure_ascii=False))
                ok("사진을 끌어 옮기면 자리가 저장됨", bool(lay) and abs(lay["x"] - after["px"]) < 1.5
                   and abs(lay["y"] - after["py"]) < 1.5,
                   f"저장 {lay} / 화면 {after['px']:.1f},{after['py']:.1f}")
                ok("옮긴 만큼 실제로 움직임", after["px"] > before["px"] + 1 and abs(after["py"] - before["py"]) > 0.5,
                   f"전 {before['px']:.1f},{before['py']:.1f} → 후 {after['px']:.1f},{after['py']:.1f}")
                ok("옮긴 사진은 자유 배치(ph-free)", after["free"] and not before["free"])
                ok("선택 표시·플로팅 바 버튼 활성", page.eval_on_selector("#wdPage .wd-ph.sel", "e => !!e")
                   and not page.is_disabled("#wpbLarge") and not page.is_disabled("#wpbReset"))
                page.screenshot(path=str(SHOT / "preview_v118_photo_layout.png"))
                print("· preview_v118_photo_layout.png 저장 (사진 배치 모드)")
                page.evaluate("() => window.NurungjiTest.goDay('2026-11-24')")
                page.wait_for_timeout(400)
                week_diary()
                page.wait_for_timeout(600)
                again = photo_box(pid0)
                ok("다시 그려도 사진 자리 유지", again["w"] > 0 and abs(again["px"] - lay["x"]) < 1.5
                   and abs(again["py"] - lay["y"]) < 1.5,
                   f"저장 {lay['x']:.1f},{lay['y']:.1f} / 다시 {again['px']:.1f},{again['py']:.1f}")

                # 14-4) 크기 버튼 — 크게 / 작게 / ＋ / − / 모서리 끌기
                photo_mode(True)
                tap_photo(pid0)
                sel0 = photo_box(pid0)
                page.click("#wpbLarge")
                page.wait_for_timeout(450)
                big = photo_box(pid0)
                lay_big = stored_layout("2026-11-23", 0)
                ok("‘크게’로 사진 폭이 커짐", big["w"] > sel0["w"] * 1.1 and bool(lay_big),
                   f"{sel0['w']:.0f}px → {big['w']:.0f}px ({lay_big['w'] if lay_big else '-'}%)")
                page.click("#wpbSmall")
                page.wait_for_timeout(450)
                small = photo_box(pid0)
                ok("‘작게’로 사진 폭이 작아짐", small["w"] < big["w"] * 0.9,
                   f"{big['w']:.0f}px → {small['w']:.0f}px")
                page.click("#wpbPlus")
                page.wait_for_timeout(450)
                plus = photo_box(pid0)
                page.click("#wpbMinus")
                page.wait_for_timeout(450)
                minus = photo_box(pid0)
                ok("＋/－ 버튼으로 폭 조절", plus["w"] > small["w"] and minus["w"] < plus["w"],
                   f"{small['w']:.0f} → ＋{plus['w']:.0f} → －{minus['w']:.0f}")
                hb = page.evaluate("""() => {
                    const el = document.querySelector('#wdPage .wd-ph[data-date="2026-11-23"].sel .wd-ph-handle');
                    if (!el) return null;
                    const r = el.getBoundingClientRect();
                    return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
                  }""")
                ok("선택한 사진에 크기 조절 손잡이", bool(hb))
                if hb:
                    page.mouse.move(hb["x"], hb["y"])
                    page.mouse.down()
                    page.mouse.move(hb["x"] + 20, hb["y"] + 12, steps=8)
                    page.mouse.move(hb["x"] + 38, hb["y"] + 22, steps=8)
                    page.mouse.up()
                    page.wait_for_timeout(500)
                resized = photo_box(pid0)
                lay_resized = stored_layout("2026-11-23", 0)
                ok("모서리를 끌어 크기 조절", resized["w"] > minus["w"] * 1.05 and bool(lay_resized),
                   f"{minus['w']:.0f}px → {resized['w']:.0f}px")
                ratio_ok = page.evaluate("""(pid) => {
                    const el = document.querySelector('#wdPage .wd-ph[data-pid="' + pid + '"]');
                    if (!el) return null;
                    const r = el.getBoundingClientRect();
                    return { box: r.width / r.height, ar: Number(el.dataset.ar) };
                  }""", pid0)
                ok("사진 비율 유지(상자 비율 = 사진 비율)", bool(ratio_ok) and abs(ratio_ok["box"] - ratio_ok["ar"]) < 0.1,
                   json.dumps(ratio_ok, ensure_ascii=False))

                # 14-5) 백업 JSON 에 사진 자리·크기가 담기고 복원에서 되살아난다
                final_layout = stored_layout("2026-11-23", 0)
                backup = page.evaluate("""async () => {
                    const b = await window.NurungjiTest.buildBackup();
                    const d = (b.days || []).find(x => x.date === '2026-11-23');
                    return d ? { layout: (d.photos || [])[0].layout || null, n: (d.photos || []).length } : null;
                  }""")
                ok("백업 JSON 에 사진 자리·크기", bool(backup) and backup["layout"] is not None
                   and abs(backup["layout"]["x"] - final_layout["x"]) < 0.01,
                   json.dumps(backup, ensure_ascii=False))
                page.evaluate("""async () => {
                    const d = await window.NurungjiTest.getDay('2026-11-23');
                    delete d.photos[0].layout;
                    const open = () => new Promise(res => { const r = indexedDB.open('nurungji-diary', 3); r.onsuccess = () => res(r.result); });
                    const db = await open();
                    await new Promise((res, rej) => {
                      const t = db.transaction(['days'], 'readwrite');
                      t.objectStore('days').put(d);
                      t.oncomplete = res; t.onerror = () => rej(t.error);
                    });
                  }""")
                page.evaluate("""async () => {
                    const d = await window.NurungjiTest.getDay('2026-11-23');
                    const obj = { days: [{ date: '2026-11-23', photos: [{ id: d.photos[0].id, layout: { x: 12.5, y: 8.25, w: 30, h: 22 } }] }] };
                    await window.NurungjiTest.applyBackup(obj, 'merge');
                  }""")
                restored = stored_layout("2026-11-23", 0)
                ok("복원하면 사진 자리·크기가 되살아남", bool(restored) and abs(restored["x"] - 12.5) < 0.01
                   and abs(restored["w"] - 30) < 0.01, json.dumps(restored, ensure_ascii=False))

                # 14-5b) v1.3.6 — 예전 백업(단일 mood 문자열)과 새 백업(moods 배열) 둘 다 읽는다
                page.evaluate("""async () => {
                    await window.NurungjiTest.applyBackup({ days: [
                        { date: '2026-11-10', mood: 'calm' },
                        { date: '2026-11-11', moods: ['drink', 'steamy'], mood: 'drink' }
                      ] }, 'merge');
                  }""")
                b1 = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-10'); return { moods: d.moods || [], mood: d.mood || '' }; }")
                b2 = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-11'); return { moods: d.moods || [], mood: d.mood || '' }; }")
                ok("예전 백업의 단일 기분도 복원", b1["moods"] == ["calm"] and b1["mood"] == "calm",
                   json.dumps(b1, ensure_ascii=False))
                ok("새 백업의 여러 기분 복원", b2["moods"] == ["drink", "steamy"] and b2["mood"] == "drink",
                   json.dumps(b2, ensure_ascii=False))

                # 14-6) 초기화 → 기본 배치(칸 아래 나란히)로
                page.evaluate("() => window.NurungjiTest.goWeek('diary')")
                page.wait_for_timeout(600)
                photo_mode(True)
                tap_photo(pid0)
                page.click("#wpbReset")
                page.wait_for_timeout(800)
                after_reset = stored_layout("2026-11-23", 0)
                strip_el = page.evaluate("""() => {
                    const el = document.querySelector('#wdPage .wd-ph[data-date="2026-11-23"]');
                    return el ? { free: el.classList.contains('ph-free'),
                                  auto: el.classList.contains('ph-auto') || el.dataset.auto != null } : null;
                  }""")
                ok("‘초기화’로 기본(자동) 배치로 돌아감", after_reset is None and bool(strip_el) and strip_el["auto"],
                   json.dumps(strip_el, ensure_ascii=False))

                # 14-7) 다시 자리를 잡아 두고 PDF 에서 같은 비율로 찍히는지
                drag_photo(pid0, 30, 26)
                page.click("#wpbLarge")
                page.wait_for_timeout(500)
                pdf_layout = stored_layout("2026-11-23", 0)
                page.click("#wpbDone")
                page.wait_for_timeout(300)
                ok("‘완료’로 배치 모드 종료", (page.get_attribute("#wzPhoto", "aria-pressed") or "") == "false"
                   and not page.eval_on_selector("#weekDiary", "e => e.classList.contains('photo-mode')"))
                page.evaluate("() => document.body.classList.add('year-preview')")
                yr2 = page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
                ok("1년 PDF 장 수 그대로(64)", yr2.get("pages") == 64, str(yr2.get("pages")))
                pdf_photo = page.evaluate("""(pid) => {
                    for (const pg of document.querySelectorAll('.year-page.yp-week')) {
                      for (const cell of pg.querySelectorAll('.yw-day')) {
                        const dt = cell.querySelector('.yw-ddate');
                        if (!dt || dt.textContent.trim() !== '11.23') continue;
                        const layer = cell.querySelector('.yw-phlayer');
                        const ph = cell.querySelector('.yw-ph[data-pid="' + pid + '"]');
                        if (!layer || !ph) return null;
                        const L = layer.getBoundingClientRect(), R = ph.getBoundingClientRect();
                        return { x: (R.x - L.x) / L.width * 100, y: (R.y - L.y) / L.height * 100,
                                 w: R.width / L.width * 100, h: R.height / L.height * 100,
                                 boxAr: R.width / R.height, ar: Number(ph.dataset.ar),
                                 free: ph.classList.contains('ph-free'),
                                 page: pg.dataset.page };
                      }
                    }
                    return null;
                  }""", pid0)
                ok("PDF 날짜 칸에 사진이 찍힘", bool(pdf_photo), json.dumps(pdf_photo, ensure_ascii=False))
                if pdf_photo:
                    ok("PDF 사진 위치·크기가 화면에서 맞춘 값 그대로",
                       abs(pdf_photo["x"] - pdf_layout["x"]) < 1.5 and abs(pdf_photo["y"] - pdf_layout["y"]) < 1.5
                       and abs(pdf_photo["w"] - pdf_layout["w"]) < 1.5,
                       f"화면 {pdf_layout['x']:.1f},{pdf_layout['y']:.1f} {pdf_layout['w']:.1f}% / PDF {pdf_photo['x']:.1f},{pdf_photo['y']:.1f} {pdf_photo['w']:.1f}%")
                    ok("PDF 사진도 사진 비율 유지", abs(pdf_photo["boxAr"] - pdf_photo["ar"]) < 0.06,
                       f"상자 {pdf_photo['boxAr']:.3f} vs 사진 {pdf_photo['ar']:.3f}")
                    page.locator('.year-page[data-page="%s"]' % pdf_photo["page"]).first.screenshot(
                        path=str(SHOT / "preview_v118_photo_pdf.png"))
                    print("· preview_v118_photo_pdf.png 저장 (PDF 주간 장에 찍힌 사진)")
                # 다이어리 보기의 메모 장과 PDF 결산 장이 같은 자리인지
                pdf_memo = page.evaluate("""() => {
                    const pg = document.querySelector('.year-page[data-page="memo-11"]');
                    if (!pg) return null;
                    const s = pg.querySelector('.yq-stage').getBoundingClientRect();
                    return [...pg.querySelectorAll('.yq-item')].map(e => {
                      const r = e.getBoundingClientRect();
                      return { x: (r.x - s.x) / s.width * 100, y: (r.y - s.y) / s.height * 100,
                               w: r.width / s.width * 100, h: r.height / s.height * 100 };
                    }).sort((a, b) => a.x - b.x);
                  }""")
                ok("PDF 결산 장도 캔버스 자리 그대로", bool(pdf_memo) and len(pdf_memo) == len(rec_geom)
                   and all(abs(a["x"] - b["x"]) < 0.8 and abs(a["y"] - b["y"]) < 0.8 and abs(a["w"] - b["w"]) < 0.8
                           for a, b in zip(pdf_memo, rec_geom)),
                   json.dumps((pdf_memo or [])[:2], ensure_ascii=False))
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.wait_for_timeout(300)

                # 14-8) 한 달 다이어리 PDF
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.wait_for_timeout(300)
                page.click("#settingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                page.wait_for_timeout(700)
                # v1.2.3 — 설정 화면의 앱 버전은 build.gradle.kts 의 versionName 과 같아야 한다
                ok("설정 화면 앱 버전이 build.gradle versionName 과 같음",
                   f"버전 {APP_VERSION_NAME}" in (page.text_content("#appInfo") or ""),
                   page.text_content("#appInfo"))
                ok("한 달 PDF 연도·달 고르기", page.is_visible("#pdfMonthYear") and page.is_visible("#pdfMonth")
                   and page.locator("#pdfMonth option").count() == 12,
                   page.eval_on_selector("#pdfMonth", "e => e.value"))
                ok("한 달 PDF 안내 문구", "장입니다" in (page.text_content("#pdfMonthNote") or ""),
                   (page.text_content("#pdfMonthNote") or "")[:90])
                page.select_option("#pdfMonth", "11")
                page.wait_for_timeout(300)
                mnote = page.text_content("#pdfMonthNote") or ""
                ok("고른 달 안내가 11월로 바뀜", "11월" in mnote, mnote[:80])
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(300)
                page.evaluate("() => document.body.classList.add('year-preview')")
                mr = page.evaluate("async () => await window.NurungjiTest.buildMonthPrint(2026, 11)")
                ok("한 달 PDF = 그 달 주간 + 메모 1장", mr.get("pages") == mr.get("weeks") + 1
                   and mr.get("month") == 11 and 3 <= mr.get("weeks") <= 6,
                   json.dumps({k: mr.get(k) for k in ("pages", "weeks", "months", "month")}, ensure_ascii=False))
                month_only = page.evaluate("""() => {
                    const pages = [...document.querySelectorAll('.year-page')];
                    const memos = pages.filter(p => (p.dataset.page || '').startsWith('memo-')).map(p => p.dataset.page);
                    const mnums = pages.filter(p => p.classList.contains('yp-week'))
                      .map(p => (p.querySelector('.yw-mnum') || {}).textContent || '').map(s => s.trim());
                    return { memos, mnums, n: pages.length };
                  }""")
                ok("한 달 PDF 는 그 달 장만", month_only["memos"] == ["memo-11"]
                   and month_only["mnums"] and all(m == "11" for m in month_only["mnums"]),
                   json.dumps(month_only, ensure_ascii=False)[:150])
                pdf_photos = page.evaluate("() => document.querySelectorAll('.year-page .yw-ph, .year-page .yq-photo').length")
                ok("한 달 PDF 에도 사진", pdf_photos >= 1, str(pdf_photos))
                page.pdf(path=str(SHOT / "preview_v118_month_print.pdf"), landscape=True,
                         print_background=True, prefer_css_page_size=True)
                try:
                    mreader = PdfReader(str(SHOT / "preview_v118_month_print.pdf"))
                    ok("한 달 PDF 파일 장수·가로 A4", len(mreader.pages) == mr.get("pages")
                       and float(mreader.pages[0].mediabox.width) > float(mreader.pages[0].mediabox.height),
                       f"{len(mreader.pages)}쪽")
                except Exception as e:  # noqa: BLE001
                    ok("한 달 PDF 파일 장수·가로 A4", False, str(e)[:80])
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.wait_for_timeout(300)

                # ── 15) v1.1.8 — 사진 자르기 (종이 다이어리·일간·월별 메모) ──
                week_diary()
                page.wait_for_timeout(600)
                photo_mode(True)
                pid28 = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-28')).photos[0].id")
                tap_photo(pid28)
                sel_pid = (page.evaluate("() => window.NurungjiTest.photoDebug().sel") or {}).get("pid")
                ok("자르기 전 사진 선택", bool(sel_pid), str(sel_pid))
                page.click("#wpbCrop")
                page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                page.wait_for_timeout(500)
                cd0 = page.evaluate("() => window.NurungjiTest.cropDebug()")
                ok("사진 배치 바에서 자르기 창 열림", bool(cd0) and cd0["nw"] > 0 and cd0["stage"]["w"] > 60,
                   json.dumps({k: cd0[k] for k in ("nw", "nh", "ratio", "stage")} if cd0 else None, ensure_ascii=False))
                ok("자르기 미리보기가 사진 비율 그대로",
                   bool(cd0) and abs(cd0["stage"]["w"] / cd0["stage"]["h"] - cd0["nw"] / cd0["nh"]) < 0.06,
                   f"{cd0['stage']['w'] / cd0['stage']['h']:.3f} vs {cd0['nw'] / cd0['nh']:.3f}" if cd0 else "-")
                page.screenshot(path=str(SHOT / "preview_v118_crop.png"))
                print("· preview_v118_crop.png 저장 (사진 자르기 창)")
                # 1:1 비율 상자
                page.click('#cropRatios .mini-btn[data-ratio="1:1"]')
                page.wait_for_timeout(350)
                cd1 = page.evaluate("() => window.NurungjiTest.cropDebug()")
                box_px = (cd1["box"]["w"] / 100 * cd1["stage"]["w"], cd1["box"]["h"] / 100 * cd1["stage"]["h"])
                ok("1:1 비율 상자", abs(box_px[0] - box_px[1]) < 2.0, f"{box_px[0]:.1f}×{box_px[1]:.1f}px")
                # 모서리를 끌어 자를 범위 줄이기
                se = page.evaluate("""() => {
                    const h = document.querySelector('#cropBox .cb-h[data-h="se"]');
                    if (!h) return null;
                    const r = h.getBoundingClientRect();
                    return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
                  }""")
                if se:
                    page.mouse.move(se["x"], se["y"])
                    page.mouse.down()
                    page.mouse.move(se["x"] - 22, se["y"] - 14, steps=8)
                    page.mouse.move(se["x"] - 40, se["y"] - 26, steps=8)
                    page.mouse.up()
                    page.wait_for_timeout(400)
                cd2 = page.evaluate("() => window.NurungjiTest.cropDebug()")
                ok("모서리를 끌어 자를 범위 조절", bool(se) and cd2["box"]["w"] < cd1["box"]["w"] - 1,
                   f"{cd1['box']['w']:.1f}% → {cd2['box']['w']:.1f}%")
                before_meta = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", sel_pid)
                page.click("#cropApply")
                page.wait_for_timeout(1400)
                ok("적용하면 자르기 창이 닫힘", not page.is_visible("#cropModal"))
                after_meta = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", sel_pid)
                ok("자른 사진이 새 크기로 저장됨", bool(before_meta) and bool(after_meta)
                   and after_meta["w"] < before_meta["w"] and after_meta["h"] < before_meta["h"]
                   and after_meta["size"] > 0,
                   f"{before_meta['w']}×{before_meta['h']} → {after_meta['w']}×{after_meta['h']} ({after_meta['size']}B)")
                ok("1:1로 잘라 비율이 바뀜", abs(after_meta["w"] / after_meta["h"] - 1) < 0.08,
                   f"{after_meta['w'] / after_meta['h']:.3f}")
                ok("자른 뒤 날짜 칸 사진 비율도 반영", page.evaluate("""async (pid) => {
                    const d = await window.NurungjiTest.getDay('2026-11-28');
                    const p = (d.photos || []).find(x => x.id === pid);
                    return p ? Math.abs(p.w / p.h - 1) < 0.08 : false;
                  }""", sel_pid))
                photo_mode(False)

                # 일간 사진 목록 → 전체화면 → ✂️
                page.evaluate("() => window.NurungjiTest.goDay('2026-11-28')")
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(900)
                page.click("#photoGrid .photo-thumb")
                page.wait_for_selector("#lightbox:not(.hidden)", timeout=6000)
                page.wait_for_timeout(500)
                ok("전체화면 사진 바에 자르기 버튼", page.is_visible("#lbCrop"))
                page.click("#lbCrop")
                page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                page.wait_for_timeout(500)
                ok("일간 사진도 자르기 창 열림", bool(page.evaluate("() => window.NurungjiTest.cropDebug()")))
                page.click('#cropModal [data-close="cropModal"]')
                page.wait_for_timeout(300)
                page.click('#lightbox [data-close="lightbox"]')
                page.wait_for_timeout(300)

                # 월별 메모 사진 → ✂️
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(900)
                memo_edit(True)
                memo_pid = page.evaluate("""() => {
                    const el = document.querySelector('#memoCanvas .mm-item img');
                    if (!el) return null;
                    const item = el.closest('.mm-item');
                    return item ? item.dataset.id : null;
                }""")
                if memo_pid:
                    page.click('#memoCanvas .mm-item[data-id="%s"]' % memo_pid)
                    page.wait_for_timeout(400)
                ok("월별 메모 사진 자르기 버튼 활성", bool(memo_pid) and not page.is_disabled("#mmCrop"),
                   str(memo_pid))
                if memo_pid:
                    mpid = page.evaluate("""() => {
                        const it = window.NurungjiTest.memoDebug().rec.items.find(i => i.type === 'photo' && i.id === %r);
                        return it ? it.photoId : null;
                    }""" % memo_pid)
                    m_before = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", mpid)
                    page.click("#mmCrop")
                    page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                    page.wait_for_timeout(500)
                    page.click('#cropRatios .mini-btn[data-ratio="4:3"]')
                    page.wait_for_timeout(300)
                    page.click("#cropApply")
                    page.wait_for_timeout(1900)       # v1.2.3 — 원본 화질(0.95) 인코딩이 조금 더 걸린다
                    m_after = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", mpid)
                    ok("월별 메모 사진도 잘라서 저장됨", bool(m_before) and bool(m_after)
                       and m_after["w"] <= m_before["w"] and m_after["size"] > 0,
                       f"{m_before['w']}×{m_before['h']} → {m_after['w']}×{m_after['h']}")
                    ok("메모 사진 비율(ar)도 갱신", page.evaluate("""async (pid) => {
                        const rec = await window.NurungjiTest.getMemo('2026-11');
                        const it = (rec.items || []).find(i => i.photoId === pid);
                        const p = await window.NurungjiTest.photoMeta(pid);
                        return it ? Math.abs(it.ar - p.w / p.h) < 0.02 : false;
                      }""", mpid))

                    # ── v1.2.0 — 자른 사진의 상자 비율이 실제 사진과 같아지고, 왼쪽 끝까지 붙는다 ──
                    def memo_geom():
                        return page.evaluate("""(id) => {
                            const it = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"]');
                            if (!it) return null;
                            const img = it.querySelector('img');
                            if (!img) return null;
                            const r = it.getBoundingClientRect(), ir = img.getBoundingClientRect();
                            const cs = getComputedStyle(img);
                            const bl = parseFloat(cs.borderLeftWidth) || 0, br = parseFloat(cs.borderRightWidth) || 0;
                            const bt = parseFloat(cs.borderTopWidth) || 0, bb = parseFloat(cs.borderBottomWidth) || 0;
                            const cw = ir.width - bl - br, ch = ir.height - bt - bb;
                            const nw = img.naturalWidth || 1, nh = img.naturalHeight || 1;
                            const s = Math.min(cw / nw, ch / nh);
                            const dw = nw * s, dh = nh * s;
                            const left = ir.left + bl + (cw - dw) / 2, top = ir.top + bt + (ch - dh) / 2;
                            const cv = document.getElementById('memoCanvas').getBoundingClientRect();
                            return {
                              boxL: r.left, boxT: r.top, boxW: r.width, boxH: r.height,
                              imgL: left, imgT: top, imgW: dw, imgH: dh,
                              // 사진 요소(<img>) 상자와 메모 상자의 차 — 테두리 없이 딱 맞아야 0
                              elemL: ir.left - r.left, elemT: ir.top - r.top,
                              elemR: r.right - ir.right, elemB: r.bottom - ir.bottom,
                              // 사진 요소 안에서 그림이 덜 차지하는 여유(레터박스)
                              padL: (cw - dw) / 2, padR: (cw - dw) / 2,
                              padT: (ch - dh) / 2, padB: (ch - dh) / 2,
                              canvasL: cv.left, canvasT: cv.top, canvasW: cv.width, canvasH: cv.height,
                              ar: nw / nh, boxAr: r.width / r.height, fit: cs.objectFit
                            };
                          }""", memo_pid)

                    # 3:4(세로)로 자른다 — 예전 4:3 상자에 담기면 좌우에 빈 여백이 생기던 경우
                    mrect = page.evaluate("""(id) => {
                        const it = document.querySelector('#memoCanvas .mm-item[data-id="' + id + '"]');
                        if (!it) return null;
                        const r = it.getBoundingClientRect();
                        return { x: r.left + Math.min(4, r.width / 4), y: r.top + Math.min(4, r.height / 4) };
                      }""", memo_pid)
                    if mrect:
                        page.mouse.click(mrect["x"], mrect["y"])
                        page.wait_for_timeout(350)
                        if page.is_visible("#lightbox"):
                            page.click('#lightbox [data-close="lightbox"]')
                            page.wait_for_timeout(300)
                    page.click("#mmCrop")
                    page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                    page.wait_for_timeout(500)
                    page.click('#cropRatios .mini-btn[data-ratio="3:4"]')
                    page.wait_for_timeout(300)
                    page.click("#cropApply")
                    page.wait_for_timeout(1900)
                    g1 = memo_geom()
                    ok("3:4로 자르면 메모 상자 비율도 3:4", bool(g1) and abs(g1["boxAr"] - g1["ar"]) < 0.01
                       and abs(g1["ar"] - 0.75) < 0.06,
                       f"상자 {g1['boxAr']:.3f} vs 사진 {g1['ar']:.3f}" if g1 else "-")
                    if g1:
                        m_left = g1["imgL"] - g1["boxL"]
                        m_right = (g1["boxL"] + g1["boxW"]) - (g1["imgL"] + g1["imgW"])
                        m_top = g1["imgT"] - g1["boxT"]
                        m_bottom = (g1["boxT"] + g1["boxH"]) - (g1["imgT"] + g1["imgH"])
                        ok("선택 테두리와 <img> 요소 사이 여백 0(1px 이내)",
                           max(abs(g1["elemL"]), abs(g1["elemR"]), abs(g1["elemT"]), abs(g1["elemB"])) <= 1.0,
                           f"좌 {g1['elemL']:.1f} 우 {g1['elemR']:.1f} 상 {g1['elemT']:.1f} 하 {g1['elemB']:.1f}px")
                        ok("사진 그림이 상자 안에 빈 여백 없이 꽉 참(1px 이내)",
                           max(abs(g1["padL"]), abs(g1["padR"]), abs(g1["padT"]), abs(g1["padB"])) <= 1.0,
                           f"그림 여유 좌 {g1['padL']:.2f} 우 {g1['padR']:.2f} 상 {g1['padT']:.2f} 하 {g1['padB']:.2f}px · 전체 여백 "
                           f"좌 {m_left:.1f} 우 {m_right:.1f} 상 {m_top:.1f} 하 {m_bottom:.1f}px")
                        # 왼쪽 벽까지 끌어도 이제 실제 사진이 벽에 붙는다
                        page.mouse.move(g1["boxL"] + g1["boxW"] / 2, g1["boxT"] + g1["boxH"] / 2)
                        page.mouse.down()
                        for i in range(1, 9):
                            page.mouse.move(g1["boxL"] + g1["boxW"] / 2 - 40 * i, g1["boxT"] + g1["boxH"] / 2)
                            page.wait_for_timeout(16)
                        page.mouse.up()
                        page.wait_for_timeout(700)
                        g2 = memo_geom()
                        item_now = note_item(memo_pid)
                        ok("사진을 왼쪽 끝까지 끌면 상자가 x=0", bool(item_now) and abs(item_now["x"]) < 0.6,
                           f"x={item_now['x']:.2f}%" if item_now else "-")
                        ok("캔버스 왼쪽 벽에 사진 왼쪽 끝이 붙음(1px 이내)",
                           bool(g2) and abs(g2["imgL"] - g2["canvasL"]) <= 1.0,
                           f"사진 {g2['imgL']:.1f} vs 캔버스 {g2['canvasL']:.1f}" if g2 else "-")
                        page.screenshot(path=str(SHOT / "preview_v120_crop_ratio.png"))
                        print("· preview_v120_crop_ratio.png 저장 (자른 사진 상자 — 여백 없이 왼쪽 끝까지)")

                    # 종이 다이어리 자유 배치 사진도 자르기 뒤 상자 비율이 새 사진 비율을 따라간다
                    week_diary()
                    page.wait_for_timeout(600)
                    photo_mode(True)
                    wid = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-23')).photos[0].id")
                    page.evaluate("""async (pid) => {
                        await window.NurungjiTest.setPhotoLayout('2026-11-23', pid, { x: 8, y: 8, w: 26, h: 26 });
                      }""", wid)
                    page.wait_for_timeout(500)
                    tap_photo(wid)
                    w_before = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", wid)
                    page.click("#wpbCrop")
                    page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                    page.wait_for_timeout(500)
                    page.click('#cropRatios .mini-btn[data-ratio="3:4"]')
                    page.wait_for_timeout(300)
                    page.click("#cropApply")
                    page.wait_for_timeout(1600)
                    w_after = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", wid)
                    wlay = stored_layout("2026-11-23", 0)
                    wbox = photo_box(wid)
                    ok("종이 다이어리 사진도 잘라서 저장됨", bool(w_after) and w_after["size"] > 0
                       and abs(w_after["w"] / w_after["h"] - 0.75) < 0.06,
                       f"{w_before['w']}×{w_before['h']} → {w_after['w']}×{w_after['h']}")
                    ok("자유 배치 상자(화면) 비율이 새 사진 비율과 같음",
                       bool(wbox) and bool(w_after) and abs(wbox["w"] / wbox["h"] - w_after["w"] / w_after["h"]) < 0.03,
                       f"상자 {wbox['w'] / wbox['h']:.3f} vs 사진 {w_after['w'] / w_after['h']:.3f}" if wbox and w_after else "-")
                    wlay_pct = page.evaluate("""(pid) => {
                        const el = document.querySelector('#wdPage .wd-ph[data-pid="' + pid + '"]');
                        if (!el) return null;
                        const layer = el.closest('.wd-phlayer').getBoundingClientRect();
                        const r = el.getBoundingClientRect();
                        return { wPct: r.width / layer.width * 100, hPct: r.height / layer.height * 100 };
                      }""", wid)
                    ok("자유 배치 layout 높이도 새 비율로 저장됨",
                       bool(wlay) and bool(wlay_pct) and abs(wlay["w"] - wlay_pct["wPct"]) < 0.6
                       and abs(wlay["h"] - wlay_pct["hPct"]) < 0.6,
                       f"저장 {wlay} / 화면 {wlay_pct}" if wlay and wlay_pct else "-")
                    photo_mode(False)
                    page.wait_for_timeout(300)

                # ── 16) v1.1.9 — 확대 상태에서 사진 배치가 손가락과 1:1 · 사진 추가 속도 ──
                def set_zoom(label):
                    """확대 배율을 라벨(예: '170%')에 맞춘다 — 배율이 바뀐 뒤 다시 배치되는 시간까지 기다린다"""
                    for _ in range(6):
                        if (page.text_content("#wzLabel") or "").strip() == label:
                            page.wait_for_timeout(450)
                            return True
                        page.click("#wzIn")
                        page.wait_for_timeout(200)
                    return (page.text_content("#wzLabel") or "").strip() == label

                def zoom_out_all():
                    for _ in range(6):
                        if (page.text_content("#wzLabel") or "").strip() in ("맞춤", "100%"):
                            return
                        page.click("#wzOut")
                        page.wait_for_timeout(140)

                def place_photo(pid, x, y, w):
                    """사진 자리를 시험용으로 먼저 잡아 둔다 (칸 끝에 걸려 덜 움직이는 일이 없게)"""
                    page.evaluate("""async (a) => {
                        await window.NurungjiTest.setPhotoLayout('2026-11-23', a.pid, { x: a.x, y: a.y, w: a.w, h: a.w });
                      }""", {"pid": pid, "x": x, "y": y, "w": w})
                    page.wait_for_timeout(420)

                def drag_steps(pid, dx, dy, steps=8, focus=True):
                    """여러 번 나눠 끈다 — 누적 이동량을 매번 더하던 예전 버그면 크게 어긋난다.
                    스크롤로 사진이 화면에서 밀려 있을 수 있으니, 끌기 직전에 화면 가운데로
                    옮겨 놓고(focus) 그 자리를 기준(before)으로 잰다."""
                    if focus:
                        focus_photo(pid)
                    b = photo_box(pid)
                    sx, sy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
                    page.mouse.move(sx, sy)
                    page.mouse.down()
                    for i in range(1, steps + 1):
                        page.mouse.move(sx + dx * i / steps, sy + dy * i / steps)
                        page.wait_for_timeout(16)
                    page.mouse.up()
                    page.wait_for_timeout(450)
                    return b, photo_box(pid)

                week_diary()
                page.wait_for_timeout(500)
                photo_mode(True)
                zoom_pid = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-23')).photos[0].id")
                for label in ("135%", "170%", "210%", "260%"):
                    ok(f"확대 {label} 맞춤", set_zoom(label), (page.text_content("#wzLabel") or "").strip())
                    place_photo(zoom_pid, 8, 8, 26)
                    tap_photo(zoom_pid)                 # v1.2.1 — 먼저 선택한 사진만 끌린다
                    b0, b1 = drag_steps(zoom_pid, 40, 30)
                    dxm, dym = b1["rx"] - b0["rx"], b1["ry"] - b0["ry"]
                    ok(f"확대 {label} 에서 사진이 손가락만큼(40,30) 이동",
                       abs(dxm - 40) <= 1.5 and abs(dym - 30) <= 1.5,
                       f"실제 {dxm:.1f},{dym:.1f}px")
                    lay = stored_layout("2026-11-23", 0)
                    ok(f"확대 {label} 옮긴 자리가 그대로 저장",
                       bool(lay) and abs(lay["x"] - b1["px"]) < 1.5 and abs(lay["y"] - b1["py"]) < 1.5,
                       f"저장 {lay} / 화면 {b1['px']:.1f},{b1['py']:.1f}")
                    b1b, b2 = drag_steps(zoom_pid, -40, -30, steps=8, focus=False)
                    ok(f"확대 {label} 나눠 끌어도 이동량 그대로(가속 없음)",
                       abs((b2["rx"] - b1b["rx"]) + 40) <= 1.5 and abs((b2["ry"] - b1b["ry"]) + 30) <= 1.5,
                       f"실제 {b2['rx']-b1b['rx']:.1f},{b2['ry']-b1b['ry']:.1f}px")

                # 끄는 동안 사진이 손가락 아래에 붙어 있는지 — 중간 지점마다 간격을 잰다
                set_zoom("210%")
                place_photo(zoom_pid, 8, 8, 24)
                tap_photo(zoom_pid)
                focus_photo(zoom_pid)
                b0 = photo_box(zoom_pid)
                gx, gy = b0["x"] + b0["w"] / 3, b0["y"] + b0["h"] / 3
                page.mouse.move(gx, gy)
                page.mouse.down()
                gaps = []
                for i in range(1, 7):
                    px, py = gx + 6 * i, gy + 4 * i
                    page.mouse.move(px, py)
                    page.wait_for_timeout(40)
                    bb = photo_box(zoom_pid)
                    gx2 = bb["x"] + bb["w"] / 3 - px
                    gy2 = bb["y"] + bb["h"] / 3 - py
                    gaps.append((round(gx2, 1), round(gy2, 1)))
                page.mouse.up()
                page.wait_for_timeout(400)
                ok("끄는 동안 사진이 손가락 아래에 붙어 있음(210%)",
                   all(abs(a) <= 2.0 and abs(b) <= 2.0 for a, b in gaps), json.dumps(gaps))

                # 모서리를 끌어 크기 조절 — 확대 상태에서도 끈 만큼만 커진다
                set_zoom("210%")
                place_photo(zoom_pid, 8, 8, 24)
                tap_photo(zoom_pid)
                hb = photo_box(zoom_pid)
                hx, hy = hb["x"] + hb["w"] - 1, hb["y"] + hb["h"] - 1
                page.mouse.move(hx, hy)
                page.mouse.down()
                page.mouse.move(hx + 15, hy + 11)
                page.mouse.move(hx + 30, hy + 22)
                page.mouse.up()
                page.wait_for_timeout(450)
                hb2 = photo_box(zoom_pid)
                ok("확대 210% 에서 모서리를 끈 만큼만 커짐",
                   abs((hb2["w"] - hb["w"]) - 30) <= 5 and hb2["h"] > hb["h"],
                   f"폭 {hb['w']:.1f}→{hb2['w']:.1f}px")
                ok("크기를 바꿔도 사진 비율 유지",
                   abs((hb2["w"] / hb2["h"]) - (hb["w"] / hb["h"])) < 0.12,
                   f"{hb['w']/hb['h']:.3f} → {hb2['w']/hb2['h']:.3f}")

                # 끄는 동안 스크롤 통이 흔들리지 않는다
                focus_photo(zoom_pid)
                before_scroll = page.evaluate("() => { const s = document.getElementById('wdScroll'); return [s.scrollLeft, s.scrollTop]; }")
                drag_steps(zoom_pid, 24, 18, steps=6, focus=False)
                after_scroll = page.evaluate("() => { const s = document.getElementById('wdScroll'); return [s.scrollLeft, s.scrollTop]; }")
                ok("사진을 끄는 동안 스크롤이 흔들리지 않음",
                   abs(after_scroll[0] - before_scroll[0]) <= 2 and abs(after_scroll[1] - before_scroll[1]) <= 2,
                   f"{before_scroll} → {after_scroll}")
                zoom_out_all()
                photo_mode(False)
                page.wait_for_timeout(300)

                # 16-2) 사진 추가 속도 — 큰 원본(4000×3000)도 긴 변 1080px 로 줄여 빠르게 저장
                from PIL import Image as _Img, ImageDraw as _Draw
                big_path = ROOT / "tools" / "_sample_big_photo.jpg"
                big_img = _Img.new("RGB", (4000, 3000), "#C9D6E3")
                bd = _Draw.Draw(big_img)
                for yy in range(0, 3000, 120):
                    bd.rectangle([0, yy, 4000, yy + 40], fill="#8FA6BC")
                big_img.save(big_path, quality=88)
                page.click('.tab[data-view="day"]')
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-24'); }")
                page.wait_for_timeout(700)
                n_before = page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-24')).photos.length")
                t_import = time.time()
                page.set_input_files("#photoInput", str(big_path))
                for _ in range(120):
                    if page.evaluate("async (n) => (await window.NurungjiTest.getDay('2026-11-24')).photos.length > n", n_before):
                        break
                    time.sleep(0.1)
                took_ms = (time.time() - t_import) * 1000
                big_meta = page.evaluate("async () => { const d = await window.NurungjiTest.getDay('2026-11-24'); return d.photos[d.photos.length-1]; }")
                big_full = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", big_meta["id"])
                ok("큰 사진(4000×3000)도 긴 변 1080px 로 저장",
                   max(big_full["w"], big_full["h"]) == 1080 and abs(big_full["w"] / big_full["h"] - 4 / 3) < 0.02,
                   f"{big_full['w']}×{big_full['h']}")
                ok("사진 한 장 추가가 2초 안에 끝남(브라우저 기준)", took_ms < 2000, f"{took_ms:.0f}ms")
                ok("사진 파일이 가볍게 저장됨(1MB 이하)", big_full["size"] < 1_000_000, f"{big_full['size'] / 1024:.0f}KB")
                week_diary()
                page.wait_for_timeout(400)

                # ── 17) v1.2.1 — 주간 다이어리 보기의 ○월 메모 장에서 사진 수정 ──
                page.evaluate("async () => { await window.NurungjiTest.goDiaryMemo(2026, 11); }")
                page.wait_for_timeout(1000)
                dm0 = page.evaluate("() => window.NurungjiTest.diaryMemoDebug()")
                ok("○월 메모 장 열림(11월)", dm0.get("page") == "memo" and dm0.get("month") == "2026-11"
                   and dm0.get("elCount", 0) >= 3,
                   json.dumps({k: dm0.get(k) for k in ("page", "month", "elCount")}, ensure_ascii=False))
                photo_mode(True)
                ok("메모 장에서 🖼️ 사진 배치 켜기", page.is_visible("#wdPhotoBar")
                   and page.eval_on_selector("#weekDiary", "e => e.classList.contains('photo-mode')"),
                   page.eval_on_selector("#weekDiary", "e => e.className"))

                def wms_box(item_id):
                    return page.evaluate("""(id) => {
                        const st = document.querySelector('#wmsStage').getBoundingClientRect();
                        const el = [...document.querySelectorAll('#wmsStage .wms-item.wms-photo')].find(e => e.dataset.id === id);
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        return { id: el.dataset.id, x: r.x, y: r.y, w: r.width, h: r.height,
                                 px: (r.x - st.x) / st.width * 100, py: (r.y - st.y) / st.height * 100,
                                 pw: r.width / st.width * 100, ph: r.height / st.height * 100,
                                 sel: el.classList.contains('sel') };
                      }""", item_id)

                def wms_drag(b, dx, dy, steps=6):
                    page.mouse.move(b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
                    page.mouse.down()
                    for i in range(1, steps + 1):
                        page.mouse.move(b["x"] + b["w"] / 2 + dx * i / steps, b["y"] + b["h"] / 2 + dy * i / steps)
                        page.wait_for_timeout(16)
                    page.mouse.up()
                    page.wait_for_timeout(500)

                first_memo = [i for i in dm0["items"] if i["type"] == "photo"][0]
                b0 = wms_box(first_memo["id"])
                ok("메모 장 사진 상자에 선택 표시 훅", bool(b0) and page.locator("#wmsStage .wms-item.wms-photo").count() >= 2,
                   str(page.locator("#wmsStage .wms-item.wms-photo").count()))
                page.evaluate("() => window.NurungjiTest.setPhotoMode(false)")
                page.wait_for_timeout(150)
                photo_mode(True)
                b0 = wms_box(first_memo["id"])
                wms_drag(b0, 20, 0)
                b1 = wms_box(first_memo["id"])
                sel1 = page.evaluate("() => window.NurungjiTest.diaryMemoDebug().sel")
                ok("메모 장 미선택 사진 20px 드래그 — 자리 그대로",
                   abs(b1["px"] - b0["px"]) < 0.2 and abs(b1["py"] - b0["py"]) < 0.2,
                   f"{b0['px']:.2f},{b0['py']:.2f} → {b1['px']:.2f},{b1['py']:.2f}")
                ok("메모 장 미선택 사진은 선택만",
                   bool(sel1) and sel1.get("itemId") == first_memo["id"] and b1["sel"],
                   json.dumps(sel1, ensure_ascii=False))
                rec_still = {i["id"]: i for i in page.evaluate("() => window.NurungjiTest.diaryMemoDebug().items")}[first_memo["id"]]
                ok("메모 장 20px 끌기 뒤에도 저장된 자리 그대로",
                   abs(rec_still["x"] - first_memo["x"]) < 0.01 and abs(rec_still["y"] - first_memo["y"]) < 0.01,
                   f"{first_memo['x']:.2f},{first_memo['y']:.2f} → {rec_still['x']:.2f},{rec_still['y']:.2f}")

                # 선택된 사진을 다시 끌면 그때 옮겨지고 월별 메모 데이터에 저장된다
                stage_px = page.evaluate("() => { const r = document.querySelector('#wmsStage').getBoundingClientRect(); return { w: r.width, h: r.height }; }")
                b1 = wms_box(first_memo["id"])
                wms_drag(b1, 30, 20)
                b2 = wms_box(first_memo["id"])
                saved_memo = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[first_memo["id"]]
                ex = 30 / stage_px["w"] * 100
                ey = 20 / stage_px["h"] * 100
                ok("메모 장 선택 사진을 끈 만큼 이동",
                   abs((b2["px"] - b1["px"]) - ex) < 0.6 and abs((b2["py"] - b1["py"]) - ey) < 0.6,
                   f"실제 {b2['px'] - b1['px']:.2f},{b2['py'] - b1['py']:.2f}% (기대 {ex:.2f},{ey:.2f}%)")
                ok("메모 장 사진 자리가 월별 메모에 저장됨",
                   abs(saved_memo["x"] - b2["px"]) < 0.6 and abs(saved_memo["y"] - b2["py"]) < 0.6,
                   f"저장 {saved_memo['x']:.2f},{saved_memo['y']:.2f} / 화면 {b2['px']:.2f},{b2['py']:.2f}")
                page.screenshot(path=str(SHOT / "preview_v121_diary_memo_edit.png"))
                print("· preview_v121_diary_memo_edit.png 저장 (메모 장 사진 배치)")

                # 아래 바 — 크게 / ＋ / − / 앞으로
                page.click("#wpbLarge")
                page.wait_for_timeout(500)
                b3 = wms_box(first_memo["id"])
                saved3 = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[first_memo["id"]]
                ok("메모 장 사진 ‘크게’가 저장됨", b3["pw"] > b2["pw"] * 1.05 and abs(saved3["w"] - b3["pw"]) < 0.8,
                   f"{b2['pw']:.1f}% → {b3['pw']:.1f}% (저장 {saved3['w']:.1f}%)")
                page.click("#wpbPlus")
                page.wait_for_timeout(450)
                b4 = wms_box(first_memo["id"])
                page.click("#wpbMinus")
                page.wait_for_timeout(450)
                b5 = wms_box(first_memo["id"])
                ok("메모 장 사진 ＋/－ 버튼", b4["pw"] > b3["pw"] and b5["pw"] < b4["pw"],
                   f"{b3['pw']:.1f} → {b4['pw']:.1f} → {b5['pw']:.1f}")
                ok("메모 장에서 ‘앞으로’ 버튼 보임", page.is_visible("#wpbFront"),
                   str(page.get_attribute("#wpbFront", "hidden")))
                zmax = max(i["z"] for i in page.evaluate("() => window.NurungjiTest.diaryMemoDebug().items"))
                page.click("#wpbFront")
                page.wait_for_timeout(500)
                front = {i["id"]: i for i in page.evaluate("() => window.NurungjiTest.diaryMemoDebug().items")}[first_memo["id"]]
                zsaved = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[first_memo["id"]]
                ok("메모 장 사진 ‘앞으로’", front["z"] > zmax and zsaved["z"] == front["z"],
                   f"{zmax} → {front['z']} (저장 {zsaved['z']})")

                # 모서리를 끌어 크기 조절 (사진 비율 유지)
                b5 = wms_box(first_memo["id"])
                hx, hy = b5["x"] + b5["w"] - 1, b5["y"] + b5["h"] - 1
                page.mouse.move(hx, hy)
                page.mouse.down()
                page.mouse.move(hx + 10, hy + 6, steps=5)
                page.mouse.move(hx + 20, hy + 12, steps=5)
                page.mouse.up()
                page.wait_for_timeout(500)
                b6 = wms_box(first_memo["id"])
                saved6 = {i["id"]: i for i in page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")}[first_memo["id"]]
                ok("메모 장 모서리로 크기 조절", b6["pw"] > b5["pw"] * 1.03,
                   f"{b5['pw']:.1f}% → {b6['pw']:.1f}%")
                ok("메모 장 사진 비율 유지", bool(saved6.get("ar")) and abs((b6["w"] / b6["h"]) - saved6["ar"]) < 0.12,
                   f"상자 {b6['w'] / b6['h']:.3f} / 사진 {saved6.get('ar')}")

                # ✂️ 자르기 — 1:1 로 잘라 월별 메모 상자 비율도 따라 바뀌는지
                page.click("#wpbCrop")
                page.wait_for_selector("#cropModal:not(.hidden)", timeout=6000)
                page.wait_for_timeout(400)
                page.click('#cropRatios .mini-btn[data-ratio="1:1"]')
                page.wait_for_timeout(300)
                page.click("#cropApply")
                page.wait_for_timeout(2200)
                cropped = page.evaluate("async (pid) => await window.NurungjiTest.photoMeta(pid)", first_memo["photoId"])
                after_crop = wms_box(first_memo["id"])
                ok("메모 장 사진 자르기(1:1)", bool(cropped) and abs(cropped["w"] / cropped["h"] - 1) < 0.06,
                   json.dumps(cropped, ensure_ascii=False))
                ok("자른 사진 상자 비율도 1:1", bool(after_crop) and abs(after_crop["w"] / after_crop["h"] - 1) < 0.08,
                   f"상자 {after_crop['w'] / after_crop['h']:.3f}" if after_crop else "-")
                sel_after_crop = page.evaluate("() => window.NurungjiTest.diaryMemoDebug().sel")
                ok("자르기 뒤에도 선택 유지·바 버튼 활성",
                   bool(sel_after_crop) and sel_after_crop.get("itemId") == first_memo["id"] and not page.is_disabled("#wpbLarge"),
                   json.dumps(sel_after_crop, ensure_ascii=False))

                # 1년 PDF 결산 장에도 고친 자리 그대로
                page.evaluate("() => window.NurungjiTest.setPhotoMode(false)")
                page.wait_for_timeout(200)
                final_items = page.evaluate("async () => (await window.NurungjiTest.getMemo('2026-11')).items")
                page.evaluate("() => document.body.classList.add('year-preview')")
                page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
                page.wait_for_timeout(400)
                pdf_memo = page.evaluate("""() => {
                    const pg = document.querySelector('.year-page[data-page="memo-11"]');
                    if (!pg) return null;
                    const s = pg.querySelector('.yq-stage').getBoundingClientRect();
                    return [...pg.querySelectorAll('.yq-item')].map(e => {
                      const r = e.getBoundingClientRect();
                      return { x: (r.x - s.x) / s.width * 100, y: (r.y - s.y) / s.height * 100,
                               w: r.width / s.width * 100, h: r.height / s.height * 100 };
                    }).sort((a, b) => (a.x - b.x) || (a.y - b.y));
                  }""")
                rec_sorted = sorted([{"x": i["x"], "y": i["y"], "w": i["w"], "h": i["h"]} for i in final_items],
                                    key=lambda i: (i["x"], i["y"]))
                ok("1년 PDF 결산 장도 메모 장에서 고친 자리 그대로",
                   bool(pdf_memo) and len(pdf_memo) == len(rec_sorted) and len(pdf_memo) >= 3
                   and all(abs(a["x"] - b["x"]) < 0.9 and abs(a["y"] - b["y"]) < 0.9
                           and abs(a["w"] - b["w"]) < 0.9 for a, b in zip(pdf_memo, rec_sorted)),
                   json.dumps((pdf_memo or [])[:2], ensure_ascii=False))
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.wait_for_timeout(300)

                # ── 18) v1.2.1 — ⚡ 전기차 충전 금액 (일간 입력 · 그 달 누적 · 말일 합계) ──
                page.click('.tab[data-view="day"]')
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-10'); }")
                page.wait_for_timeout(700)
                ok("일간에 ⚡ 전기차 충전 칸", page.locator("#evCharge").count() == 1 and page.is_visible("#evCharge"))
                ok("기록 없는 달은 안내 문구만", "기록 없음" in (page.text_content("#evMonthState") or ""),
                   page.text_content("#evMonthState"))
                ok("공개 배포용 — 플레이스홀더에 예시 금액 없음",
                   "예)" not in (page.get_attribute("#evCharge", "placeholder") or ""),
                   page.get_attribute("#evCharge", "placeholder"))
                page.fill("#evCharge", "20000")
                page.wait_for_timeout(800)
                ok("충전 금액 콤마 자동 포맷", page.input_value("#evCharge") == "20,000", page.input_value("#evCharge"))
                ok("충전 금액이 그날 기록에 저장(숫자만)",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-10')).evCharge") == "20000",
                   str(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-10')).evCharge")))
                ok("넣는 즉시 그 달 누적 표시", "11월 누적 20,000원" in (page.text_content("#evMonthState") or ""),
                   page.text_content("#evMonthState"))
                ok("말일 결산 예고 문구", "말일" in (page.text_content("#evMonthLine") or ""),
                   page.text_content("#evMonthLine"))

                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-28'); }")
                page.wait_for_timeout(700)
                page.fill("#evCharge", "12500")
                page.wait_for_timeout(800)
                ok("둘째 날 충전 금액 저장",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-28')).evCharge") == "12500",
                   str(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-28')).evCharge")))
                ok("그 달 누적이 바로 다시 계산됨", "11월 누적 32,500원 · 2회" in (page.text_content("#evMonthState") or ""),
                   page.text_content("#evMonthState"))
                evs = page.evaluate("async () => await window.NurungjiTest.evMonthSum(2026, 11)")
                ok("앱이 세는 월 합계도 같음", evs.get("sum") == 32500 and evs.get("n") == 2, json.dumps(evs, ensure_ascii=False))

                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-30'); }")
                page.wait_for_timeout(700)
                ok("말일 일간은 그 달 합계", "11월 합계 32,500원 · 2회" in (page.text_content("#evMonthState") or ""),
                   page.text_content("#evMonthState"))
                ok("말일 결산 안내 문구", "말일" in (page.text_content("#evMonthLine") or ""),
                   page.text_content("#evMonthLine"))

                # 주간 종이 다이어리 · 목록 보기 머리줄 배지
                def go_diary_week(date_str):
                    """그 날짜가 속한 주를 종이 다이어리 보기로 (메모 장에서도 벗어난다)"""
                    page.evaluate("async (d) => await window.NurungjiTest.goWeekOf(d)", date_str)
                    page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
                    page.wait_for_timeout(700)

                go_diary_week("2026-11-30")

                def wd_ev(ds):
                    return page.evaluate("""(d) => {
                        const c = document.querySelector('#wdPage .wd-day[data-date="' + d + '"]');
                        if (!c) return null;
                        const el = c.querySelector('.wd-ev');
                        return el ? { text: el.textContent.trim(), total: el.classList.contains('total') } : null;
                      }""", ds)

                ev30 = wd_ev("2026-11-30")
                ok("주간 다이어리 말일 칸에 그 달 ⚡ 합계",
                   bool(ev30) and "11월 합계 32,500원" in ev30["text"] and ev30["total"],
                   json.dumps(ev30, ensure_ascii=False))
                ok("충전 기록 없는 날은 ⚡ 배지 없음", wd_ev("2026-12-01") is None and wd_ev("2026-11-29") is None,
                   json.dumps({"12.1": wd_ev("2026-12-01"), "11.29": wd_ev("2026-11-29")}, ensure_ascii=False))

                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-28'); }")
                page.wait_for_timeout(500)
                go_diary_week("2026-11-28")
                ev28 = wd_ev("2026-11-28")
                ok("충전한 날 칸에 그날 ⚡ 금액",
                   bool(ev28) and "12,500원" in ev28["text"] and not ev28["total"],
                   json.dumps(ev28, ensure_ascii=False))

                def dc_ev(ds):
                    return page.evaluate("""(d) => {
                        const c = document.querySelector('#weekView .day-card[data-date="' + d + '"]');
                        if (!c) return null;
                        const el = c.querySelector('.dc-ev');
                        return el ? { text: el.textContent.trim(), total: el.classList.contains('total') } : null;
                      }""", ds)

                week_list()
                page.wait_for_timeout(600)
                ok("목록 보기에도 그날 ⚡ 금액", bool(dc_ev("2026-11-28")) and "12,500원" in dc_ev("2026-11-28")["text"],
                   json.dumps(dc_ev("2026-11-28"), ensure_ascii=False))
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-30')")
                page.wait_for_timeout(500)
                week_list()
                page.wait_for_timeout(600)
                ok("목록 보기 말일 칸에 그 달 ⚡ 합계",
                   bool(dc_ev("2026-11-30")) and "11월 합계 32,500원" in dc_ev("2026-11-30")["text"] and dc_ev("2026-11-30")["total"],
                   json.dumps(dc_ev("2026-11-30"), ensure_ascii=False))

                # v1.2.2 — ○월 메모 장·월별 메모에는 ⚡ 충전 합계를 넣지 않는다 (사용자 지시)
                page.evaluate("async () => { await window.NurungjiTest.goDiaryMemo(2026, 11); }")
                page.wait_for_timeout(900)
                wms_ev_n = page.locator("#wdPage .wms-ev").count()
                wms_txt = page.text_content("#wdPage") or ""
                ok("○월 메모 장에는 ⚡ 충전 합계 없음", wms_ev_n == 0 and "충전 합계" not in wms_txt,
                   f"배지 {wms_ev_n}개 / {'충전 합계' in wms_txt}")
                page.screenshot(path=str(SHOT / "preview_v122_diary_memo_noev.png"))
                print("· preview_v122_diary_memo_noev.png 저장 (○월 메모 장 — ⚡ 없음)")
                page.click('.tab[data-view="memo"]')
                page.wait_for_selector("#memoCanvas", timeout=6000)
                page.wait_for_timeout(800)
                memo_ev_n = page.locator("#memoEv .memo-ev, #memoEv:not(.hidden)").count()
                memo_txt = page.text_content("#memoView") or ""
                ok("월별 메모에도 ⚡ 충전 합계 없음", memo_ev_n == 0 and "충전 합계" not in memo_txt,
                   f"배지 {memo_ev_n}개 / {'충전 합계' in memo_txt}")

                # 1년 PDF — 날짜 칸 배지 + ○월 메모 장 합계
                page.evaluate("() => document.body.classList.add('year-preview')")
                page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
                page.wait_for_timeout(400)
                pdf_ev = page.evaluate("""() => {
                    const out = { cells: [], memo: null };
                    for (const pg of document.querySelectorAll('.year-page.yp-week')) {
                      for (const cell of pg.querySelectorAll('.yw-day')) {
                        const dt = cell.querySelector('.yw-ddate');
                        if (!dt) continue;
                        const txt = dt.textContent.trim();
                        if (txt !== '11.28' && txt !== '11.30') continue;
                        const el = cell.querySelector('.yw-ev');
                        out.cells.push({ d: txt, text: el ? el.textContent.trim() : '', total: el ? el.classList.contains('total') : false });
                      }
                    }
                    const mp = document.querySelector('.year-page[data-page="memo-11"]');
                    const ev = mp ? mp.querySelector('.yq-ev') : null;
                    out.memo = ev ? ev.textContent.trim() : null;
                    return out;
                  }""")
                ok("1년 PDF 날짜 칸에 ⚡ 금액·말일 합계",
                   len(pdf_ev["cells"]) == 2
                   and any("12,500원" in c["text"] for c in pdf_ev["cells"])
                   and any("11월 합계 32,500원" in c["text"] and c["total"] for c in pdf_ev["cells"]),
                   json.dumps(pdf_ev["cells"], ensure_ascii=False))
                ok("1년 PDF ○월 메모에는 ⚡ 합계 없음", pdf_ev["memo"] is None, str(pdf_ev.get("memo")))
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.wait_for_timeout(300)

                # 백업·복원 호환
                bk = page.evaluate("""async () => {
                    const b = await window.NurungjiTest.buildBackup();
                    const d = (b.days || []).find(x => x.date === '2026-11-28');
                    return d ? d.evCharge : null;
                  }""")
                ok("백업 JSON 에 ⚡ 충전 금액", bk == "12500", str(bk))
                page.evaluate("""async () => {
                    await window.NurungjiTest.applyBackup({ days: [{ date: '2026-11-10', evCharge: '7700' }] }, 'merge');
                  }""")
                ok("복원하면 ⚡ 충전 금액도 되살아남",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-10')).evCharge") == "7700",
                   str(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-10')).evCharge")))

                # 기록이 0건인 달은 말일에도 아무것도 표시하지 않는다
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-12-31'); }")
                page.wait_for_timeout(600)
                ok("기록 없는 달 말일 안내", "기록 없음" in (page.text_content("#evMonthState") or ""),
                   page.text_content("#evMonthState"))
                go_diary_week("2026-12-31")
                ok("기록 0건인 달은 말일 칸도 비어 있음", wd_ev("2026-12-31") is None,
                   json.dumps(wd_ev("2026-12-31"), ensure_ascii=False))
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-28'); }")
                page.wait_for_timeout(500)
                go_diary_week("2026-11-28")

                # ── v1.2.3 — 근무현황: 휴일근무·오후반차 추가, 야간·병가 버튼 삭제 ──
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-29'); }")
                page.wait_for_timeout(700)
                shift_labels = page.eval_on_selector_all("#shiftRow .s-btn", "els => els.map(e => e.textContent.trim())")
                ok("근무현황 버튼 6종(휴일근무·오후반차 포함)",
                   shift_labels == ["오전근무조", "오후근무조", "휴일근무", "휴가", "오후반차", "휴무"],
                   ",".join(shift_labels))
                ok("야간·병가 선택 버튼 삭제", "야간" not in shift_labels and "병가" not in shift_labels,
                   ",".join(shift_labels))
                page.click('#shiftRow .s-btn[data-s="holiday"]')
                page.wait_for_timeout(600)
                ok("휴일근무 선택·저장",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-29')).shift") == "holiday"
                   and page.eval_on_selector('#shiftRow .s-btn[data-s="holiday"]', "e => e.classList.contains('on')"),
                   str(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-29')).shift")))
                bg_holiday = page.eval_on_selector('#shiftRow .s-btn[data-s="holiday"]', "e => getComputedStyle(e).backgroundColor")
                bg_morning = page.eval_on_selector('#shiftRow .s-btn[data-s="morning"]', "e => getComputedStyle(e).backgroundColor")
                ok("휴일근무 버튼 색이 다른 근무와 구분",
                   bg_holiday != bg_morning and bg_holiday not in ("rgba(0, 0, 0, 0)", "transparent"), bg_holiday)

                def wd_shift(ds):
                    return page.evaluate("""(d) => {
                        const c = document.querySelector('#wdPage .wd-day[data-date="' + d + '"]');
                        if (!c) return null;
                        const el = c.querySelector('.wd-sh');
                        return el ? { text: el.textContent.trim(), cls: el.className } : null;
                      }""", ds)

                def dc_shift(ds):
                    return page.evaluate("""(d) => {
                        const c = document.querySelector('#weekView .day-card[data-date="' + d + '"]');
                        if (!c) return null;
                        const el = c.querySelector('.badge.holiday, .badge.halfpm');
                        return el ? { text: el.textContent.trim(), cls: el.className } : null;
                      }""", ds)

                go_diary_week("2026-11-30")      # 일~토 장이라 11.29 는 이 주 페이지에 있다
                s29 = wd_shift("2026-11-29")
                ok("주간 종이 칸에 휴일 배지", bool(s29) and s29["text"] == "휴일근무" and "holiday" in s29["cls"],
                   json.dumps(s29, ensure_ascii=False))
                page.evaluate("async () => await window.NurungjiTest.goWeekOf('2026-11-30')")   # 목록도 일~토 7장 (11.29 가 이 주에)
                week_list()
                page.wait_for_timeout(600)
                b29 = dc_shift("2026-11-29")
                ok("목록 보기 카드에 휴일근무 배지", bool(b29) and b29["text"] == "휴일근무" and "holiday" in b29["cls"],
                   json.dumps(b29, ensure_ascii=False))

                # 1년 PDF 날짜 칸 배지
                page.evaluate("() => document.body.classList.add('year-preview')")
                # 11.29(일)가 든 주는 12월 묶음에 들어간다 (주는 목요일이 속한 달로 묶인다)
                page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026, { month: 12 })")
                page.wait_for_timeout(600)
                pdf_sh = page.evaluate("""() => {
                    for (const pg of document.querySelectorAll('.year-page.yp-week')) {
                      for (const cell of pg.querySelectorAll('.yw-day')) {
                        const dt = cell.querySelector('.yw-ddate');
                        if (!dt || dt.textContent.trim() !== '11.29') continue;
                        const el = cell.querySelector('.yw-sh');
                        return el ? { text: el.textContent.trim(), cls: el.className } : null;
                      }
                    }
                    return null;
                  }""")
                ok("1년 PDF 날짜 칸에 휴일 배지", bool(pdf_sh) and "휴일" in pdf_sh["text"] and "holiday" in pdf_sh["cls"],
                   json.dumps(pdf_sh, ensure_ascii=False))
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.wait_for_timeout(300)

                # 오후반차 — 선택·저장·종이 칸 배지
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-29'); }")
                page.wait_for_timeout(700)
                page.click('#shiftRow .s-btn[data-s="halfpm"]')
                page.wait_for_timeout(600)
                ok("오후반차 선택·저장",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-29')).shift") == "halfpm",
                   str(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-29')).shift")))
                go_diary_week("2026-11-30")
                s29b = wd_shift("2026-11-29")
                ok("주간 종이 칸에 오후반차 배지", bool(s29b) and s29b["text"] == "오후반차" and "halfpm" in s29b["cls"],
                   json.dumps(s29b, ensure_ascii=False))

                # 예전 기록(야간) 호환 — 버튼 목록엔 없지만 그 날은 보이고 끌 수 있다
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-25'); }")
                page.wait_for_timeout(700)
                legacy_labels = page.eval_on_selector_all("#shiftRow .s-btn", "els => els.map(e => e.textContent.trim())")
                ok("예전 ‘야간’ 기록은 그 날만 버튼으로 보임(호환)",
                   "야간" in legacy_labels
                   and page.eval_on_selector('#shiftRow .s-btn[data-s="night"]', "e => e.classList.contains('on')"),
                   ",".join(legacy_labels))
                ok("예전 기록에서도 선택 버튼은 6종", len(legacy_labels) == 7, ",".join(legacy_labels))

                # 원래대로 되돌린다 (다음 점검에 영향 없게) — 11.29 는 비움, 11.25 는 야간 그대로
                page.evaluate("async () => { await window.NurungjiTest.goDay('2026-11-29'); }")
                page.wait_for_timeout(600)
                page.click('#shiftRow .s-btn[data-s="halfpm"]')
                page.wait_for_timeout(600)
                ok("근무현황 같은 버튼 다시 누르면 해제",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-29')).shift") in (None, ""),
                   str(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-29')).shift")))
                ok("예전 ‘야간’ 기록은 저장된 채로 유지",
                   page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-25')).shift") == "night")
                go_diary_week("2026-11-28")

                # ── v1.2.3 — 일정이 많은 날은 칸 안 간격을 자동으로 좁혀 최대한 들어간다 ──
                before24 = page.evaluate("""async () => {
                    const d = await window.NurungjiTest.getDay('2026-11-24');
                    const before = { schedules: d.schedules, memo: d.memo };
                    d.schedules = [
                      { id: 'ds1', time: '09:00', title: '오전 점검', done: true },
                      { id: 'ds2', time: '11:00', title: '주간 회의', done: false },
                      { id: 'ds3', time: '13:00', title: '장비 정비', done: false },
                      { id: 'ds4', time: '15:00', title: '중계차 점검', done: false },
                      { id: 'ds5', time: '17:00', title: '인수인계', done: false },
                      { id: 'ds6', time: '19:00', title: '야간 송출 준비', done: false }
                    ];
                    d.memo = '오전 점검 후 회의, 오후에는 장비 정비와 중계차 점검을 했다. 퇴근 전 인수인계까지 마쳤다.';
                    await window.NurungjiTest.putDay(d);
                    return before;
                  }""")
                go_diary_week("2026-11-24")
                dens = page.evaluate("""() => {
                    const cell = document.querySelector('#wdPage .wd-day[data-date="2026-11-24"]');
                    const other = document.querySelector('#wdPage .wd-day[data-date="2026-11-27"]');
                    const body = cell.querySelector('.wd-dbody'), ob = other.querySelector('.wd-dbody');
                    return { cls: body.className, fs: parseFloat(getComputedStyle(body).fontSize),
                             ofs: parseFloat(getComputedStyle(ob).fontSize),
                             over: cell.scrollHeight - cell.clientHeight,
                             lines: cell.querySelectorAll('.wd-line').length };
                  }""")
                ok("일정 많은 날 칸이 자동으로 빽빽 모드", "dense" in dens["cls"] and dens["fs"] < dens["ofs"],
                   f"{dens['cls']} · {dens['fs']} vs {dens['ofs']}px · 일정 {dens['lines']}줄")
                ok("일정 6줄+메모가 칸 안에 잘리지 않음", dens["over"] <= 1, f"넘친 높이 {dens['over']}px")
                page.evaluate("() => document.body.classList.add('year-preview')")
                page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026, { month: 11 })")
                page.wait_for_timeout(500)
                pdf_dens = page.evaluate("""() => {
                    for (const cell of document.querySelectorAll('.year-page.yp-week .yw-day')) {
                      const dt = cell.querySelector('.yw-ddate');
                      if (!dt || dt.textContent.trim() !== '11.24') continue;
                      const b = cell.querySelector('.yw-dbody');
                      return b ? { cls: b.className, fs: parseFloat(getComputedStyle(b).fontSize) } : null;
                    }
                    return null;
                  }""")
                ok("1년 PDF 도 일정 많은 날은 빽빽 모드", bool(pdf_dens) and "dense" in pdf_dens["cls"],
                   json.dumps(pdf_dens, ensure_ascii=False))
                page.evaluate("() => window.NurungjiTest.clearYearPrint()")
                page.evaluate("() => document.body.classList.remove('year-preview')")
                page.wait_for_timeout(300)
                page.evaluate("""async (before) => {
                    const d = await window.NurungjiTest.getDay('2026-11-24');
                    d.schedules = before['schedules'];
                    d.memo = before['memo'];
                    await window.NurungjiTest.putDay(d);
                  }""", before24)
                ok("일정 많은 날 원래 기록으로 되돌림",
                   len(page.evaluate("async () => (await window.NurungjiTest.getDay('2026-11-24')).schedules")) == len(before24["schedules"]))

                # ── v1.2.3 — 상단 보조 버튼: 오늘·다이어리·설정 셋, 오늘은 더 크게 ──
                page.set_viewport_size({"width": 412, "height": 915})
                page.wait_for_timeout(400)
                bar = page.evaluate("""() => {
                    const chips = Array.from(document.querySelectorAll('.topbar-actions .chip'));
                    const tEl = document.querySelector('#todayBtn'), dEl = document.querySelector('#diaryBtn');
                    const t = tEl.getBoundingClientRect(), d = dEl.getBoundingClientRect();
                    const acts = document.querySelector('.topbar-actions');
                    return { ids: chips.map(c => c.id), labels: chips.map(c => c.textContent.trim()),
                             todayH: t.height, diaryH: d.height, todayW: t.width,
                             fs: parseFloat(getComputedStyle(tEl).fontSize),
                             dfs: parseFloat(getComputedStyle(dEl).fontSize),
                             bgToday: getComputedStyle(tEl).backgroundColor,
                             bgDiary: getComputedStyle(dEl).backgroundColor,
                             over: acts.scrollWidth - acts.clientWidth };
                  }""")
                ok("상단 보조 버튼은 오늘·다이어리·설정 3개", bar["ids"] == ["todayBtn", "diaryBtn", "settingsBtn"],
                   ",".join(bar["ids"]))
                ok("상단에서 캘린더·백업 버튼 삭제", page.locator("#syncBtn, #backupBtn").count() == 0
                   and "캘린더" not in bar["labels"] and "백업" not in bar["labels"], ",".join(bar["labels"]))
                ok("‘오늘’ 버튼이 다른 버튼보다 크고 강조됨",
                   bar["fs"] > bar["dfs"] and bar["todayH"] >= bar["diaryH"] + 4 and bar["bgToday"] != bar["bgDiary"],
                   f"글자 {bar['fs']} vs {bar['dfs']} / 높이 {bar['todayH']:.0f} vs {bar['diaryH']:.0f}px / {bar['bgToday']}")
                ok("412px 폭에서 상단 버튼 한 줄", bar["over"] <= 1, f"넘침 {bar['over']}px")

                page.set_viewport_size({"width": 360, "height": 780})
                page.wait_for_timeout(400)
                fit360 = page.evaluate("""() => {
                    const acts = document.querySelector('.topbar-actions');
                    const chips = Array.from(document.querySelectorAll('.topbar-actions .chip'));
                    const rows = new Set(chips.map(c => { const r = c.getBoundingClientRect(); return Math.round(r.top + r.height / 2); }));
                    const right = Math.max(...chips.map(c => c.getBoundingClientRect().right));
                    return { over: acts.scrollWidth - acts.clientWidth, rows: rows.size,
                             right, actsRight: acts.getBoundingClientRect().right,
                             labels: chips.map(c => c.textContent.trim()) };
                  }""")
                ok("360px 폭에서도 상단 3버튼이 한 줄에 잘림 없이", fit360["over"] <= 1 and fit360["rows"] == 1
                   and fit360["right"] <= fit360["actsRight"] + 1,
                   f"넘침 {fit360['over']} / 줄 {fit360['rows']} / 끝 {fit360['right']:.0f} vs {fit360['actsRight']:.0f}")
                page.screenshot(path=str(SHOT / "preview_v123_topbar_360.png"))
                print("· preview_v123_topbar_360.png 저장 (360px 폭 상단 버튼)")
                page.set_viewport_size({"width": 412, "height": 915})
                page.wait_for_timeout(300)

                # 설정 안에서 캘린더 동기화·.ics 가져오기를 그대로 쓸 수 있다
                page.click("#settingsBtn")
                page.wait_for_selector("#settingsModal:not(.hidden)")
                page.wait_for_timeout(600)
                ok("설정 안에 캘린더 동기화 버튼", page.is_visible("#calSync") and page.is_visible("#calSyncMonth")
                   and "캘린더 동기화" in (page.text_content("#settingsModal") or ""),
                   str(page.text_content("#calSync")))
                ok("설정 안에 .ics 파일 가져오기", page.is_visible("#icsImport"))
                ok("설정 안에 드라이브 백업·PDF·내보내기 그대로",
                   page.is_visible("#driveBackup") and page.is_visible("#pdfHere") and page.is_visible("#exportJson"))
                page.screenshot(path=str(SHOT / "preview_v123_settings_calendar.png"))
                print("· preview_v123_settings_calendar.png 저장 (설정 안 캘린더 동기화)")
                page.click('[data-close="settingsModal"]')
                page.wait_for_timeout(300)

                ok("JS 오류 없음", not errors, "; ".join(errors[:3]))

                print("\n[기능 점검]")
                bad = 0
                for name, good, detail in checks:
                    print(("  ✓ " if good else "  ✗ ") + name + (f"  ({detail})" if detail and not good else ""))
                    bad += 0 if good else 1
                print(f"  → {len(checks) - bad}/{len(checks)} 통과")
                if bad:
                    sys.exit(1)
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
