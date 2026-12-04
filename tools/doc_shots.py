#!/usr/bin/env python3
"""공개용 미리보기(preview_*.png · PDF) 다시 찍기 — **금액 숫자 없이**.

`tools/preview.py` 는 기능 점검용이라 합산·OCR·지수 비교를 하려고 예시 금액을 넣는다.
그 화면을 그대로 저장하면 README·깃허브에 개인 금융 금액처럼 보이는 숫자가 남으므로,
공개되는 미리보기는 이 스크립트로 따로 찍는다.

    python3 tools/doc_shots.py

- 시드는 preview.py 의 SEED 를 그대로 쓰고, 찍기 전에 **계좌 금액·월별 정산 금액을 모두 비운다**.
- 샘플 영수증 카드 이미지도 금액 없이 그린다.
- 기능 점검(preview.py)은 그대로 302개를 돌리며, 그 스크린샷은 preview_run/ 에 남는다.
"""
import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading
import time

import preview as pv

ROOT = pv.ROOT
PORT = 8793

BLANK = r"""
async () => {
  const open = () => new Promise((res, rej) => {
    const r = indexedDB.open('nurungji-diary', 3);
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
  const db = await open();
  const read = (store) => new Promise((res, rej) => {
    const q = store.getAll(); q.onsuccess = () => res(q.result || []); q.onerror = () => rej(q.error);
  });
  const tx = db.transaction(['days', 'months', 'memos'], 'readwrite');
  const days = await read(tx.objectStore('days'));
  for (const d of days) {
    if (d.account) { d.account.amount = ''; d.account.pension = ''; d.account.isa = ''; }
    tx.objectStore('days').put(d);
  }
  const months = await read(tx.objectStore('months'));
  for (const m of months) {
    for (const it of (m.items || [])) if ('amount' in it) it.amount = '';
    tx.objectStore('months').put(m);
  }
  const memos = await read(tx.objectStore('memos'));
  for (const m of memos) {
    m.note = '';
    for (const it of (m.items || [])) {
      if ('amount' in it) it.amount = '';
      if (it.type === 'note' && /\d[\d,]*/.test(it.text || '')) it.text = '관리비 자동이체 · 급여 입금';
    }
    tx.objectStore('memos').put(m);
  }
  await new Promise((res, rej) => { tx.oncomplete = res; tx.onerror = () => rej(tx.error); });
  return { days: days.length, months: months.length, memos: memos.length };
}
"""


# v1.3.10 계좌 한 줄 3칸 미리보기용 **예시 금액** (실제 기록 아님 — 딱 떨어지는 숫자)
SAMPLE_ACCOUNT = r"""async () => {
  const db = await new Promise((res, rej) => {
    const r = indexedDB.open('nurungji-diary', 3);
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
  const get = k => new Promise((res, rej) => {
    const q = db.transaction(['days']).objectStore('days').get(k);
    q.onsuccess = () => res(q.result || null); q.onerror = () => rej(q.error);
  });
  const put = rows => new Promise((res, rej) => {
    const t = db.transaction(['days'], 'readwrite');
    rows.forEach(r => t.objectStore('days').put(r));
    t.oncomplete = res; t.onerror = () => rej(t.error);
  });
  const prev = await get('2026-11-26'), cur = await get('2026-11-27');
  if (!prev || !cur) return false;
  prev.account = Object.assign({}, prev.account, { amount: '11,930,000', pension: '9,900,000', isa: '2,030,000' });
  cur.account = Object.assign({}, cur.account, {
    amount: '12,000,000', pension: '10,000,000', isa: '2,000,000',
    index: {
      kospi: { value: 2540.12, diff: -12.34, pct: -0.48 },
      kosdaq: { value: 708.99, diff: -3.21, pct: -0.45 },
      at: '2026-11-27T15:30:00+09:00', source: 'manual', fetchedAt: Date.now()
    }
  });
  await put([prev, cur]);
  return true;
}"""


def make_cards():
    """금액 숫자 없이 그린 시연용 카드 (관리비·급여·자산)"""
    from PIL import Image, ImageDraw, ImageFont
    fonts = ["/workspace/work/fonts/NotoSansCJKkr-Bold.otf",
             "/workspace/work/fonts/NotoSansCJKkr-Medium.otf"]

    def F(idx, size):
        try:
            return ImageFont.truetype(fonts[idx], size)
        except Exception:  # noqa: BLE001
            return ImageFont.load_default()

    out = []

    def card(name, title, sub, rows, total_label, accent, footer):
        W, H = 760, 1000
        im = Image.new("RGB", (W, H), "#FFFFFF")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 14], fill=accent)
        d.text((50, 58), title, font=F(0, 50), fill="#2E3835")
        d.text((50, 126), sub, font=F(1, 27), fill="#8A7F6A")
        y = 200
        d.line([50, y, W - 50, y], fill="#DED3BD", width=3)
        y += 28
        for label in rows:
            d.text((60, y), label, font=F(1, 29), fill="#4A5450")
            bar = 210
            d.rounded_rectangle([W - 60 - bar, y + 6, W - 60, y + 30], radius=6, fill="#EFE7D8")
            y += 54
            d.line([60, y - 14, W - 60, y - 14], fill="#F0EADC", width=2)
        y += 26
        d.text((60, y), total_label, font=F(1, 29), fill="#6B6153")
        y += 44
        d.rounded_rectangle([60, y + 4, 60 + 320, y + 52], radius=8, fill="#EFE7D8")
        d.text((60, H - 88), footer, font=F(1, 25), fill="#9B917F")
        path = ROOT / "tools" / f"_doc_{name}.png"
        im.save(path)
        out.append(path)

    card("관리비", "관리비 영수증", "우리 집 · 자동이체",
         ["전기료", "수도·온수", "지역난방", "공용관리비"], "합계", "#B4482F", "자동이체 · 매월 출금")
    card("급여", "급여명세서", "우리 회사 · 월 급여",
         ["기본급", "제수당", "소득세·보험", "실지급액"], "세전 합계", "#3F6E9A", "급여일 입금 · 계좌 확인")
    card("자산", "월말 자산현황", "월말 기준",
         ["퇴직연금", "ISA 계좌", "주식 평가"], "총 자산", "#3F5533", "전월 대비 확인")
    return out


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(pv.WWW))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    from playwright.sync_api import sync_playwright

    cards = make_cards()
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 412, "height": 915}, device_scale_factor=2)
            # 점검 날짜를 시드(11-23~29)의 ‘이번 주’로 고정한다 — 실행한 날짜가 다르면
            # 오늘/이번 달이 달라져 ○월 메모·날짜 칸이 빈 화면으로 찍힌다 (preview.py 와 같은 방식)
            page.add_init_script("""(() => {
              const OFFSET = new Date('2026-11-29T10:00:00+09:00').getTime() - Date.now();
              const Real = Date;
              class FixedDate extends Real {
                constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
                static now() { return Real.now() + OFFSET; }
              }
              window.Date = FixedDate;
            })();""")
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=10000)
            page.evaluate(pv.SEED)
            blanked = page.evaluate(BLANK)
            print("· 금액 비운 시드", json.dumps(blanked, ensure_ascii=False))
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=10000)
            time.sleep(0.9)

            def shot(name, note):
                page.screenshot(path=str(ROOT / name))
                print(f"· {name} 저장 ({note})")

            def week_diary():
                """주간 다이어리 보기의 ‘주간 장’이 보이게 한다 (○월 메모 장에 있으면 그 달 주간으로)"""
                page.click('.tab[data-view="week"]')
                page.wait_for_timeout(250)
                if page.is_visible("#weekView"):
                    page.click('#weekModeSeg [data-weekmode="diary"]')
                page.wait_for_timeout(350)
                if not page.locator("#wdPage .wd-grid").count():
                    page.evaluate("() => { const b = document.querySelector('#wdPage .wd-tab[data-m=\"11\"]'); if (b) b.click(); }")
                    page.wait_for_timeout(700)
                # 그 달 첫 주가 아니라 사진이 있는 ‘이번 주’로 돌아간다
                page.click("#todayBtn")
                page.wait_for_timeout(600)
                if not page.locator("#wdPage .wd-grid").count():
                    page.click('.tab[data-view="week"]')
                    page.wait_for_timeout(300)
                    page.click('#weekModeSeg [data-weekmode="diary"]')
                    page.wait_for_timeout(500)
                page.wait_for_selector("#wdPage .wd-grid", timeout=8000)
                page.wait_for_timeout(500)

            def week_list():
                page.click('.tab[data-view="week"]')
                page.wait_for_timeout(250)
                if page.is_visible("#weekDiary"):
                    page.click('#weekModeSeg [data-weekmode="list"]')
                page.wait_for_selector("#weekView .day-card", timeout=8000)
                page.wait_for_timeout(350)

            def open_day(date_str):
                """샘플 기록이 있는 날을 연다 — 오늘이 다른 주여도 그 주로 옮겨 간다."""
                week_list()
                if not page.locator(f'.day-card[data-date="{date_str}"]').count():
                    page.evaluate(f"async () => await window.NurungjiTest.goWeekOf('{date_str}')")
                    week_list()
                page.click(f'.day-card[data-date="{date_str}"]')
                page.wait_for_selector("#dayView:not(.hidden)", timeout=6000)
                page.wait_for_timeout(700)

            # ── 주간 다이어리 보기 / 확대 / 목록 ─────────────────
            week_diary()
            shot("preview_weekly_diary_view.png", "주간 다이어리 보기")
            page.click("#wzIn")
            page.wait_for_timeout(260)
            page.click("#wzIn")
            page.wait_for_timeout(700)
            shot("preview_weekly_diary_zoom.png", "다이어리 확대")
            page.click("#wzOut")
            page.wait_for_timeout(240)
            page.click("#wzOut")
            page.wait_for_timeout(500)
            week_list()
            shot("preview_weekly.png", "목록 보기")

            # ── 일간 + 계좌 현황 (금액은 빈 칸) ────────────────
            open_day("2026-11-27")
            shot("preview_daily.png", "일간")
            page.eval_on_selector("#accountCard", "el => el.scrollIntoView({block: 'start'})")
            page.wait_for_timeout(500)
            shot("preview_account.png", "계좌 현황")
            shot("preview_account_sum.png", "계좌 현황(자동 합산 칸)")
            shot("preview_account_ocr.png", "계좌 현황(캡처 OCR 칸)")
            week_list()
            open_day("2026-11-28")
            shot("preview_daily_weekend.png", "주말 일간")

            # ── 월별 메모 캔버스 (금액 없는 카드) ───────────────
            page.click('.tab[data-view="memo"]')
            page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
            page.wait_for_selector("#memoCanvas", timeout=6000)
            page.wait_for_timeout(500)
            page.set_input_files("#memoPhotoInput", [str(p) for p in cards])
            page.wait_for_selector("#memoCanvas .mm-item", timeout=20000)
            time.sleep(1.2)

            def memo_canvas_box():
                return page.eval_on_selector("#memoCanvas", "e => { const r = e.getBoundingClientRect(); return {x:r.x, y:r.y, w:r.width, h:r.height}; }")

            def memo_item_box(idx):
                return page.eval_on_selector_all(
                    "#memoCanvas .mm-item",
                    "els => { const e = els[%d]; const r = e.getBoundingClientRect(); return {x:r.x, y:r.y, w:r.width, h:r.height}; }" % idx)

            def memo_drag_to(idx, px, py):
                # v1.2.1 — 선택되지 않은 사진은 첫 터치에 선택만 되므로 먼저 골라 둔다
                item_id = page.eval_on_selector_all(
                    "#memoCanvas .mm-item",
                    "els => els[%d] ? els[%d].dataset.id : ''" % (idx, idx))
                if item_id:
                    page.evaluate("(id) => window.NurungjiTest.memoSelect(id)", item_id)
                    page.wait_for_timeout(150)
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
                page.wait_for_timeout(420)

            memo_drag_to(2, 62, 4)
            memo_drag_to(1, 33, 5)
            memo_drag_to(0, 4, 4)
            page.click("#memoAddNote")
            page.wait_for_timeout(700)
            page.keyboard.type("관리비 자동이체 · 급여 입금")
            page.wait_for_timeout(500)
            # 글상자를 아래쪽으로 옮겨 둔다
            b = memo_item_box(3)
            tx = memo_canvas_box()["x"] + memo_canvas_box()["w"] * 0.36 + 12
            ty = memo_canvas_box()["y"] + memo_canvas_box()["h"] * 0.6 + 7
            page.mouse.move(b["x"] + 12, b["y"] + 7)
            page.mouse.down()
            page.mouse.move((b["x"] + 12 + tx) / 2, (b["y"] + 7 + ty) / 2, steps=8)
            page.mouse.move(tx, ty, steps=8)
            page.mouse.up()
            page.wait_for_timeout(900)
            page.fill("#memoLineInput", "관리비 자동이체 · 급여 입금 확인")
            page.wait_for_timeout(1200)
            # v1.2.2 — 배치를 끝내고 종이처럼 보는 화면으로 되돌린 뒤 찍는다
            page.click("#memoPhotoMode")
            page.wait_for_timeout(500)
            shot("preview_monthly_memo.png", "월별 메모 캔버스")
            page.click("#memoZoom")
            page.wait_for_timeout(600)
            shot("preview_monthly_memo_zoom.png", "월별 메모 확대")
            page.click("#memoZoom")
            page.wait_for_timeout(400)
            shot("preview_v118_memo_note.png", "월별 메모 글상자")

            # ── 다이어리 보기의 ○월 메모 장 ─────────────────────
            week_diary()
            page.wait_for_timeout(400)
            page.evaluate("() => { const b = document.querySelector('#wdPage .wd-tab[data-m=\"memo\"]'); if (b) b.click(); }")
            page.wait_for_timeout(900)
            shot("preview_v118_diary_memo.png", "다이어리 보기 · ○월 메모 장")

            # ── 사진 배치 모드 / 자르기 ─────────────────────────
            week_diary()
            page.wait_for_timeout(500)
            try:
                page.wait_for_selector("#wdPage .wd-ph", timeout=6000)
            except Exception:  # noqa: BLE001
                print("  · 이 주에는 사진이 없습니다")
            page.click("#wzPhoto")
            page.wait_for_timeout(500)
            pid = page.evaluate("""() => {
                const el = document.querySelector('#wdPage .wd-ph'); return el ? el.dataset.pid : null;
            }""")
            pdate = page.evaluate("""() => {
                const el = document.querySelector('#wdPage .wd-ph'); return el ? el.dataset.date : null;
            }""")
            print("  · 사진 배치 미리보기 사진:", pid)
            if pid:
                page.evaluate("""(pid) => {
                    const el = document.querySelector('#wdPage .wd-ph[data-pid="' + pid + '"]');
                    if (!el) return;
                    el.scrollIntoView({block: 'center', inline: 'center'});
                    const ev = (type, target) => target.dispatchEvent(new PointerEvent(type, {
                      bubbles: true, cancelable: true, pointerId: 3, isPrimary: true, button: 0,
                      buttons: type === 'pointerup' ? 0 : 1, clientX: 1, clientY: 1
                    }));
                    ev('pointerdown', el);
                    ev('pointerup', window);          // 누르기만 하고 끝낸다 — 끌기로 저장되지 않게
                  }""", pid)
                page.wait_for_timeout(400)
                shot("preview_v118_photo_layout.png", "사진 배치 모드")
                page.evaluate("""async (pid) => { await window.NurungjiTest.openCropModal(pid); }""", pid)
                page.wait_for_timeout(700)
                shot("preview_v118_crop.png", "사진 자르기")
                page.evaluate("() => window.NurungjiTest.closeCropModal()")
                page.wait_for_timeout(300)
            # 시연용으로 눌렀던 사진을 원래 자리(칸 아래 나란히)로 되돌린다 — 미리보기에 흔적을 남기지 않는다
            if pid and pdate:
                page.evaluate("""async (a) => { await window.NurungjiTest.setPhotoLayout(a.date, a.pid, null); }""",
                              {"date": pdate, "pid": pid})
                page.wait_for_timeout(400)
            page.click("#wzPhoto")
            page.wait_for_timeout(300)

            # ── 세로·가로 화면 ───────────────────────────────
            week_diary()
            page.wait_for_timeout(500)
            shot("preview_v117_portrait_diary.png", "세로 화면 다이어리")
            week_list()
            shot("preview_v117_portrait_days.png", "세로 화면 목록")
            page.set_viewport_size({"width": 915, "height": 412})
            page.wait_for_timeout(800)
            week_diary()
            page.wait_for_timeout(600)
            shot("preview_v117_landscape_diary.png", "가로 화면 다이어리")
            page.evaluate("() => { const s = document.getElementById('wdScroll'); if (s) s.scrollTop = s.scrollHeight; }")
            page.wait_for_timeout(600)
            shot("preview_v117_landscape_bottom.png", "가로 화면 아래쪽")
            page.click('.tab[data-view="memo"]')
            page.wait_for_selector("#memoView:not(.hidden)", timeout=6000)
            page.wait_for_timeout(900)
            shot("preview_landscape_memo.png", "가로 화면 월별 메모")
            page.set_viewport_size({"width": 412, "height": 915})
            page.wait_for_timeout(700)

            # ── 1년 PDF · 한 달 PDF (금액 빈 상태) ──────────────
            page.evaluate("() => document.body.classList.add('year-preview')")
            yr = page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
            page.wait_for_timeout(800)
            print("· 1년 PDF 페이지", yr.get("pages"))
            page.pdf(path=str(ROOT / "preview_year_print.pdf"), landscape=True,
                     print_background=True, prefer_css_page_size=True)
            print("· preview_year_print.pdf 저장")
            # 한 주 장 · ○월 메모 장 화면 — 장 전체가 담기도록 요소를 그대로 찍는다
            wk_id = page.evaluate("""() => {
                const p = [...document.querySelectorAll('.year-page[data-page^="week-"]')]
                  .find(x => x.querySelector('.yw-ph'));
                return p ? p.dataset.page : null;
              }""")
            wk_page = (page.locator(f".year-page[data-page='{wk_id}']").first if wk_id
                       else page.locator(".year-page[data-page^='week-']").first)
            wk_page.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            wk_page.screenshot(path=str(ROOT / "preview_year_week.png"))
            print("· preview_year_week.png 저장 (1년 PDF 주간 장)")
            memo_page = page.locator(".year-page[data-page='memo-11']").first
            memo_page.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            memo_page.screenshot(path=str(ROOT / "preview_year_month_memo.png"))
            print("· preview_year_month_memo.png 저장 (1년 PDF 11월 메모 장)")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")
            page.wait_for_timeout(300)
            page.evaluate("() => document.body.classList.remove('year-preview')")
            mr = page.evaluate("async () => await window.NurungjiTest.buildMonthPrint(2026, 11)")
            page.wait_for_timeout(800)
            print("· 한 달 PDF 페이지", mr.get("pages"))
            page.pdf(path=str(ROOT / "preview_v118_month_print.pdf"), landscape=True,
                     print_background=True, prefer_css_page_size=True)
            print("· preview_v118_month_print.pdf 저장")
            page.evaluate("() => window.NurungjiTest.clearYearPrint()")

            # ── v1.3.10 계좌 한 줄 3칸 (예시 금액 · 실제 기록 아님) ──
            page.evaluate(SAMPLE_ACCOUNT)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=10000)
            page.wait_for_timeout(700)
            open_day("2026-11-27")
            page.eval_on_selector("#accountCard", "el => el.scrollIntoView({block: 'start'})")
            page.wait_for_timeout(600)
            shot("preview_v1310_strip.png", "계좌 한 줄 3칸 (예시 금액)")
            # 주간·PDF 날짜 칸 자금현황 — 1년 PDF의 그 주 장을 그대로 찍는다 (칸 아래 3칸 줄이 보이게)
            page.set_viewport_size({"width": 412, "height": 915})
            page.wait_for_timeout(400)
            page.evaluate("() => document.body.classList.add('year-preview')")
            page.evaluate("async () => await window.NurungjiTest.buildYearPrint(2026)")
            page.wait_for_timeout(900)
            wk_id = page.evaluate("""() => {
                const p = [...document.querySelectorAll('.year-page[data-page^="week-"]')]
                  .find(x => x.querySelector('.yw-day[data-date="2026-11-27"]'));
                return p ? p.dataset.page : null;
              }""")
            wk_page = (page.locator(f".year-page[data-page='{wk_id}']").first if wk_id
                       else page.locator(".year-page[data-page^='week-']").first)
            wk_page.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            wk_page.screenshot(path=str(ROOT / "_v1310_week_full.png"))
            # 아래 두 줄(11.25~11.28)만 잘라 — 날짜 칸 맨 아래 자금현황 3칸이 잘 보이게
            from PIL import Image
            im = Image.open(ROOT / "_v1310_week_full.png")
            W, H = im.size
            im.crop((0, int(H * 0.55), W, int(H * 0.995))).save(ROOT / "preview_v1310_week.png")
            (ROOT / "_v1310_week_full.png").unlink()
            print("· preview_v1310_week.png 저장 (날짜 칸 자금현황 3칸)")
            page.evaluate("() => { window.NurungjiTest.clearYearPrint(); document.body.classList.remove('year-preview'); }")
            page.set_viewport_size({"width": 412, "height": 915})
            page.wait_for_timeout(500)

            # ── 🔍 내용 검색 (v1.3.1) ──────────────────────
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(600)
            shot("preview_v131_topbar.png", "상단 버튼 4개 · 화면 폭 가득")
            page.click("#searchBtn")
            page.wait_for_timeout(500)
            page.fill("#searchInput", "점검")
            page.wait_for_timeout(1000)
            shot("preview_v131_search_phone.png", "내용 검색 (폰)")
            page.click("[data-close='searchModal']")
            page.wait_for_timeout(400)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.wait_for_timeout(800)
            page.click("#searchBtn")
            page.wait_for_timeout(500)
            page.fill("#searchInput", "관리비")
            page.wait_for_timeout(1000)
            shot("preview_v131_search_pc.png", "내용 검색 (PC · 월별 메모 결과)")
            page.click("[data-close='searchModal']")
            page.wait_for_timeout(300)
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    main()
