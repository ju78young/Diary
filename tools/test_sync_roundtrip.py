#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
☁️ 폰 ↔ PC 동기화 왕복 점검 (Playwright · v1.3.8)

    python3 tools/test_sync_roundtrip.py

사용자 제보: 폰과 PC 사이 동기화·백업이 **두 번째부터 실패**했다.
원인 — 구글 드라이브 API v3 에서 기존 파일을 덮어쓸 때는 PATCH(files.update) 인데
화면이 POST(files.create)를 보내고 있었다. 그래서 처음 파일이 만들어진 뒤의 갱신이
모두 실패했고, 드라이브에는 12-02 에 노트북이 만든 빈 `nurungji_diary_sync.json`(234B)만 남았다.

확인하는 것
  1. 빈 기기(PC)가 먼저 동기화 → 드라이브에 빈 동기화 파일이 생긴다 (제보 상황 재현)
  2. 기록이 있는 폰이 동기화 → 빈 파일이 폰 기록을 지우지 않고, 같은 파일을 PATCH 로 갱신
  3. 폰에서 고쳐 다시 동기화(3회차) → 같은 파일 1개, 드라이브 내용이 바뀜
  4. PC 가 check() 로 폰 수정을 받고, 화면이 주간 보기로 튀지 않는다
  5. 가짜 드라이브가 POST 갱신을 405 로 거절하고 PATCH 만 받는다 (회귀 방지)
  6. 백업 파일(`누룽지_위클리다이어리_백업.json`) 생성(POST) + 갱신(PATCH) + POST 갱신 거절
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parents[1]
OUT = HERE / "preview_run" / "synctest"
PKG = OUT / "누룽지 다이어리 PC"
PORT = 8893
BASE = "http://127.0.0.1:%d/" % PORT
PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

SYNC_NAME = "nurungji_diary_sync.json"
BACKUP_NAME = "누룽지_위클리다이어리_백업.json"
CID = "cid-test.apps.googleusercontent.com"

SEED_DAY = """async ({ date, memo, photo }) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const day = {
    date, weather: 'sunny', temp: '12도', shift: 'morning', mood: 'good', memo,
    schedules: [{ id: 's1', time: '09:00', title: '아침 회의', done: false }],
    photos: [], meals: { breakfast: '', lunch: '김치찌개', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [], account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '12000', updatedAt: Date.now()
  };
  if (photo) {
    const p = await new Promise(res => {
      const c = document.createElement('canvas'); c.width = 400; c.height = 300;
      const g = c.getContext('2d'); g.fillStyle = '#E9C88A'; g.fillRect(0, 0, 400, 300);
      g.fillStyle = '#B96B45'; g.fillRect(20, 20, 200, 120);
      c.toBlob(res, 'image/jpeg', 0.9);
    });
    const id = 'ptest' + Math.floor(Math.random() * 100000);
    await new Promise(res => {
      const t = db.transaction('photos', 'readwrite');
      t.objectStore('photos').put({ id, day: date, cat: 'day', blob: p, thumb: p, w: 400, h: 300, ts: Date.now() });
      t.oncomplete = res;
    });
    day.photos.push({ id, w: 400, h: 300, ts: Date.now() });
  }
  await new Promise(res => {
    const t = db.transaction('days', 'readwrite');
    t.objectStore('days').put(day);
    t.oncomplete = res;
  });
  db.close();
  return true;
}"""

READ_STATE = """async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const days = await new Promise(res => {
    const q = db.transaction('days').objectStore('days').getAll();
    q.onsuccess = () => res(q.result || []);
  });
  const photos = await new Promise(res => {
    const q = db.transaction('photos').objectStore('photos').getAll();
    q.onsuccess = () => res(q.result || []);
  });
  db.close();
  return {
    days: days.map(d => ({ date: d.date, memo: d.memo, photos: (d.photos || []).length })),
    photoBlobs: photos.map(p => ({ id: p.id, size: p.blob ? p.blob.size : 0 }))
  };
}"""

EDIT_DAY = """async ({ date, memo }) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const day = await new Promise(res => {
    const q = db.transaction('days').objectStore('days').get(date);
    q.onsuccess = () => res(q.result);
  });
  day.memo = memo;
  day.updatedAt = Date.now() + 1000;
  await new Promise(res => {
    const t = db.transaction('days', 'readwrite');
    t.objectStore('days').put(day); t.oncomplete = res;
  });
  db.close();
  return day.memo;
}"""


def build_package():
    if OUT.exists():
        import shutil
        shutil.rmtree(OUT)
    subprocess.run([sys.executable, str(HERE / "desktop" / "build_pc.py"), "--out", str(OUT)],
                   check=True, cwd=str(HERE / "desktop"))


def start_server():
    proc = subprocess.Popen([sys.executable, "server.py", "--no-open", "--port", str(PORT), "--mock"],
                            cwd=str(PKG), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(40):
        try:
            with urllib.request.urlopen(BASE + "api/info", timeout=1) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.25)
    proc.terminate()
    raise SystemExit("서버가 뜨지 않았습니다")


def api(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path.lstrip("/"), data=data,
                                 headers={"Content-Type": "application/json"}, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def multipart(boundary, meta, content, ctype):
    """app.js 의 multipart() 와 같은 모양 (meta 가 None 이면 본문만 — 갱신용)"""
    s = ""
    if meta:
        s += "--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n%s\r\n" % (boundary, json.dumps(meta))
    s += "--%s\r\nContent-Type: %s; charset=UTF-8\r\n\r\n%s\r\n--%s--" % (boundary, ctype, content, boundary)
    return s.encode("utf-8")


def upload(method, file_id, body, boundary):
    url = ("https://www.googleapis.com/upload/drive/v3/files/%s?uploadType=multipart&fields=id,name,modifiedTime,size"
           % file_id) if file_id else \
          "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,modifiedTime,size"
    import base64
    return api("/api/upload", {"method": method, "url": url,
                               "headers": {"Content-Type": "multipart/related; boundary=" + boundary},
                               "dataB64": base64.b64encode(body).decode("ascii")})


def main():
    fails = []

    def check(cond, label):
        print(("  OK   " if cond else "  FAIL ") + label)
        if not cond:
            fails.append(label)

    print("· PC 패키지 빌드")
    build_package()
    print("· 가짜 드라이브 서버 시작")
    proc = start_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ---------- 1) 빈 PC 가 먼저 동기화 → 빈 파일 ----------
            pc = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                     timezone_id="Asia/Seoul").new_page()
            errors = []
            pc.on("pageerror", lambda e: errors.append(str(e)))
            pc.set_default_timeout(90000)
            pc.goto(BASE, wait_until="networkidle")
            pc.wait_for_timeout(1000)
            pc.evaluate("() => window.NurungjiSync.setProvider('drive')")   # v1.7.0 — 기본은 GitHub, 이 점검은 드라이브 길
            pc.evaluate("() => window.NurungjiSync.setClient(%s, '')" % json.dumps(CID))
            pc.evaluate("() => window.NurungjiSync.connect()")
            pc.wait_for_timeout(1500)
            check(pc.evaluate("() => window.NurungjiSync.isConnected()"), "PC 연결(가짜 드라이브)")
            r = pc.evaluate("() => window.NurungjiSync.sync({silent:true})")
            check(bool(r and r.get("ok")), "PC 첫 동기화 %s" % (r,))
            st = api("/api/mock/state")
            sync_files = [f for f in st["files"] if f["name"] == SYNC_NAME]
            # v1.5.9 — 빈 파일에도 prefs(일간 항목 설정)가 들어가 400B 를 조금 넘는다
            check(len(sync_files) == 1 and sync_files[0]["size"] < 700,
                  "빈 동기화 파일 1개 생성 (%s B)" % (sync_files[0]["size"] if sync_files else None))
            check((st.get("sync") or {}).get("days") == [], "빈 파일에 기록 0건")

            # ---------- 2) 기록 있는 폰이 동기화 (2회차 = PATCH) ----------
            phone = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                        timezone_id="Asia/Seoul").new_page()
            phone.set_default_timeout(90000)
            phone.goto(BASE, wait_until="networkidle")
            phone.wait_for_timeout(1000)
            phone.evaluate(SEED_DAY, {"date": "2026-11-27", "memo": "폰에서 쓴 일기", "photo": True})
            phone.evaluate("() => window.NurungjiSync.setProvider('drive')")  # v1.7.0
            phone.evaluate("() => window.NurungjiSync.setClient(%s, '')" % json.dumps(CID))
            phone.evaluate("() => window.NurungjiSync.connect()")
            phone.wait_for_timeout(1200)
            r2 = phone.evaluate("() => window.NurungjiSync.sync({silent:true})")
            check(bool(r2 and r2.get("ok")), "폰 동기화(빈 파일 위) %s" % (r2,))
            st2 = api("/api/mock/state")
            sync_files2 = [f for f in st2["files"] if f["name"] == SYNC_NAME]
            check(len(sync_files2) == 1, "동기화 파일이 늘지 않고 같은 파일을 갱신 (%d개)" % len(sync_files2))
            days2 = (st2.get("sync") or {}).get("days", [])
            check([d.get("memo") for d in days2] == ["폰에서 쓴 일기"],
                  "빈 파일이 폰 기록을 덮어쓰지 않고 올라감 %s" % ([d.get("memo") for d in days2],))
            has_photo = any(f["name"].startswith("nurungji_photo_") for f in st2["files"])
            check(has_photo, "폰 사진도 드라이브에 올라감")
            mine = phone.evaluate(READ_STATE)
            check(len(mine["days"]) == 1, "폰 로컬 기록 그대로 있음 %s" % (mine["days"],))

            # ---------- 3) 폰 수정 → 3회차 갱신 ----------
            phone.evaluate(EDIT_DAY, {"date": "2026-11-27", "memo": "폰에서 고침"})
            r3 = phone.evaluate("() => window.NurungjiSync.sync({silent:true})")
            check(bool(r3 and r3.get("ok")), "폰 3회차 동기화 %s" % (r3,))
            st3 = api("/api/mock/state")
            sync_files3 = [f for f in st3["files"] if f["name"] == SYNC_NAME]
            check(len(sync_files3) == 1, "3회차에도 같은 파일 1개")
            check([d.get("memo") for d in (st3.get("sync") or {}).get("days", [])] == ["폰에서 고침"],
                  "드라이브에 폰 수정 반영")

            # ---------- 4) PC 가 받고, 화면이 주간으로 튀지 않는다 ----------
            pc.locator(".tab[data-view='day']").click()
            pc.wait_for_timeout(500)
            pc.evaluate("() => window.NurungjiSync.check()")
            pc.wait_for_timeout(3000)
            st4 = pc.evaluate(READ_STATE)
            check([d["memo"] for d in st4["days"]] == ["폰에서 고침"], "PC 가 폰 수정을 받음 %s" % (st4["days"],))
            view = pc.evaluate("() => { const t = document.querySelector('.tab.on'); return t ? t.dataset.view : ''; }")
            check(view == "day", "기록을 받아도 보던 화면(일간) 그대로 [%s]" % view)
            info = pc.locator("#syncInfo").inner_text()
            check("마지막 동기화" in info, "동기화 상태 표시 [%s]" % info)
            check(not errors, "PC 화면 JS 오류 없음 %s" % (errors[:2],))

            # ---------- 5) 백업 파일도 생성(POST) → 갱신(PATCH) ----------
            api("/api/oauth/start", {"clientId": CID, "clientSecret": ""})
            b1 = multipart("nurungjitest1", {"name": BACKUP_NAME, "mimeType": "application/json"},
                           json.dumps({"app": "nurungji-weekly-diary", "days": [{"date": "2026-11-01"}]}),
                           "application/json")
            u1 = upload("POST", None, b1, "nurungjitest1")
            check(u1.get("status") == 200, "백업 파일 첫 생성(POST) %s" % (u1.get("status"),))
            bid = (json.loads(u1.get("body") or "{}")).get("id") if u1.get("body") else ""
            b2 = multipart("nurungjitest2", None,
                           json.dumps({"app": "nurungji-weekly-diary", "days": [{"date": "2026-11-01"},
                                                                              {"date": "2026-11-02"}]}),
                           "application/json")
            u2 = upload("PATCH", bid, b2, "nurungjitest2")
            check(u2.get("status") == 200, "백업 파일 갱신(PATCH) %s" % (u2.get("status"),))
            u2b = upload("PATCH", bid, b2, "nurungjitest3")
            check(u2b.get("status") == 200, "백업 파일 3회차 갱신(PATCH) %s" % (u2b.get("status"),))
            u3 = upload("POST", bid, b2, "nurungjitest4")          # 예전 코드처럼 POST 로 갱신 시도
            check(u3.get("status") == 405, "가짜 드라이브가 POST 갱신을 거절(405) %s" % (u3.get("status"),))
            bp = multipart("nurungjitest5", {"name": BACKUP_NAME, "parents": ["x"]},
                           json.dumps({}), "application/json")
            u4 = upload("PATCH", bid, bp, "nurungjitest5")          # PATCH 에 parents 를 넣은 경우
            check(u4.get("status") == 400, "PATCH 에 parents 를 넣으면 400 %s" % (u4.get("status"),))
            st5 = api("/api/mock/state")
            backups = [f for f in st5["files"] if f["name"] == BACKUP_NAME]
            check(len(backups) == 1, "백업 파일도 1개만 (중복 생성 없음) %d" % len(backups))

            browser.close()
    finally:
        proc.terminate()

    # ---------- 6) 화면 코드가 방식을 제대로 넘기는지 (정적 확인) ----------
    sync_src = (HERE / "app/src/main/assets/www/sync.js").read_text(encoding="utf-8")
    app_src = (HERE / "app/src/main/assets/www/app.js").read_text(encoding="utf-8")
    check("const method = opts.fileId ? 'PATCH' : 'POST';" in sync_src, "sync.js — 갱신은 PATCH")
    check("uploadBegin(w.id, syncClientId(), method, url" in sync_src, "sync.js — 폰 다리에도 방식 전달")
    check(re.search(r"netUpload\(clientId, url, headers, bodyText, method\)", app_src) is not None,
          "app.js — netUpload 가 방식을 받음")
    check("method = 'PATCH';" in app_src and "method = 'POST';" in app_src, "app.js — 드라이브 백업도 갱신은 PATCH")
    check("'.tab.on'" in sync_src, "sync.js — 보던 화면을 그대로 다시 그린다")
    check("abort" in sync_src.lower(), "sync.js — 응답 없는 요청을 실패로 끝낸다")

    print()
    if fails:
        print("실패 %d건" % len(fails))
        for f in fails:
            print(" -", f)
        return 1
    print("모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
