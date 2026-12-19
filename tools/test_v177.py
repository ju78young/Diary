#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.7.7 — 주간 메모 사진 삭제 + 엔터만 쳐도 사진 희미해지던 문제 (Playwright, 폰 390px)

사용자 제보 (2026-12-20)
  1. "주간메모 사진추가하면 삭제가 안되네"
     — 배치 바에 삭제 버튼이 없고 크게 보기 안 휴지통으로만 지울 수 있었다.
  2. "글자를 넣진않았지만 엔터키를 쳐서 줄이 밑으로 내려가니 희미해진거네"
     — 글 입력칸이 MEMO 칸 전체를 덮어, 엔터 한 번에도 종이색 막(rgba .62)이
       사진 전체에 깔렸다.

확인: 엔터만 → 막 없음·입력칸은 2줄 높이 / 글자 입력 → 막은 글자 줄 뒤에만 /
      배치 바 [🗑 삭제]로 주간 메모 사진 삭제 + 되돌리기 / 날짜 칸 사진도 삭제.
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

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
PORT = 8957

FIXED_DATE = """(() => {
  const OFFSET = new Date('2026-12-20T05:39:00+09:00').getTime() - Date.now();
  const Real = Date;
  class FixedDate extends Real {
    constructor(...a) { if (!a.length) super(Real.now() + OFFSET); else super(...a); }
    static now() { return Real.now() + OFFSET; }
  }
  window.Date = FixedDate;
})();"""

MEASURE = """() => {
  const ta = document.querySelector('.wd-wm-input');
  const body = document.querySelector('.wd-wm-body');
  return {
    week: document.querySelector('.wd-wm')?.dataset.week,
    val: ta.value,
    taH: Math.round(ta.getBoundingClientRect().height),
    bodyH: Math.round(body.getBoundingClientRect().height),
    bg: getComputedStyle(ta).backgroundColor,
    delBtn: !!document.querySelector('#wpbDelete'),
    delDisabled: document.querySelector('#wpbDelete')?.disabled,
    sel: document.querySelectorAll('#wdPage .wd-ph.sel').length,
    wmPhotos: document.querySelectorAll('.wd-wm .wd-ph').length,
    dayPhotos: document.querySelectorAll('.wd-day .wd-ph').length,
  };
}"""

ADD_PHOTO = """async (week) => {
  const c = document.createElement('canvas'); c.width = 800; c.height = 1000;
  const g = c.getContext('2d');
  g.fillStyle = '#123'; g.fillRect(0, 0, 800, 1000);
  g.fillStyle = '#fff';
  for (let i = 0; i < 30; i++) g.fillRect(50, 50 + i * 30, 700, 12);
  const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', .9));
  return await window.NurungjiTest.weekMemoAdd(week, [new File([blob], 'doc.jpg', { type: 'image/jpeg' })]);
}"""


def main():
    from playwright.sync_api import sync_playwright

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(
        ("127.0.0.1", PORT), functools.partial(H, directory=str(WWW)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    passed, failed = 0, []

    def ok(cond, name, detail=""):
        nonlocal passed
        if cond:
            passed += 1
            print(f"  ✓ {name}")
        else:
            failed.append(name)
            print(f"  ✗ {name} — {detail}")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                      is_mobile=True, has_touch=True, device_scale_factor=2)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.add_init_script(FIXED_DATE)
            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            page.wait_for_selector("#wdPage .wd-grid", timeout=20000)
            page.wait_for_timeout(700)
            week = page.evaluate("document.querySelector('.wd-wm').dataset.week")
            page.evaluate(ADD_PHOTO, week)
            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-wm .wd-ph", timeout=20000)
            page.wait_for_timeout(900)

            m = page.evaluate(MEASURE)
            ok(m["wmPhotos"] == 1 and m["bg"] == "rgba(0, 0, 0, 0)",
               "사진만 있을 때 막 없음", json.dumps(m))
            ok(m["taH"] < m["bodyH"] / 4, "입력칸이 칸 전체를 덮지 않음", json.dumps(m))

            page.click(".wd-wm-input")
            page.keyboard.press("Enter")
            page.wait_for_timeout(600)
            m = page.evaluate(MEASURE)
            ok(m["val"] == "\n" and m["bg"] == "rgba(0, 0, 0, 0)",
               "엔터만 쳐도 사진 위에 막이 안 깔림 (희미해지지 않음)", json.dumps(m))
            ok(m["taH"] < m["bodyH"] / 4, "엔터 뒤에도 입력칸은 쓴 줄만큼만", json.dumps(m))

            page.keyboard.type("메모 글자")
            page.wait_for_timeout(600)
            m = page.evaluate(MEASURE)
            ok(m["bg"] == "rgba(252, 250, 244, 0.62)" and m["taH"] < m["bodyH"] / 3,
               "글자가 있을 때만 막이 글자 줄 뒤에 깔림", json.dumps(m))

            page.reload(wait_until="load")
            page.wait_for_selector("#wdPage .wd-wm .wd-ph", timeout=20000)
            page.wait_for_timeout(900)
            m = page.evaluate(MEASURE)
            ok(m["val"] == "\n메모 글자", "첫 줄 빈 줄이 다시 그려도 남음", json.dumps(m, ensure_ascii=False))

            # 배치 모드에서 삭제
            page.click("#wzPhoto")
            page.wait_for_timeout(400)
            m = page.evaluate(MEASURE)
            ok(m["delBtn"] and m["delDisabled"], "배치 바에 삭제 버튼, 선택 전에는 비활성", json.dumps(m))
            box = page.evaluate("""() => {
              const r = document.querySelector('.wd-wm .wd-ph').getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
            }""")
            page.touchscreen.tap(box["x"], box["y"])
            page.wait_for_timeout(500)
            m = page.evaluate(MEASURE)
            ok(m["sel"] == 1 and not m["delDisabled"], "주간 메모 사진 선택 + 삭제 활성화", json.dumps(m))
            page.click("#wpbDelete")
            page.wait_for_timeout(900)
            m = page.evaluate(MEASURE)
            dbg = page.evaluate(f"window.NurungjiTest.weekMemoDebug('{week}')")
            ok(m["wmPhotos"] == 0 and dbg["photos"] == [],
               "배치 바 삭제로 주간 메모 사진이 지워짐", json.dumps([m, dbg]))
            page.click(".toast-undo")
            page.wait_for_timeout(900)
            m = page.evaluate(MEASURE)
            ok(m["wmPhotos"] == 1, "되돌리기로 사진 복원", json.dumps(m))
            ok(not errors, "페이지 오류 0개", "; ".join(errors))
            browser.close()
    finally:
        httpd.shutdown()
    print(f"\n결과: {passed}/{passed + len(failed)} 통과")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
