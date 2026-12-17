#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""📅 v1.7.1 점검 — 구글 캘린더 비공개 주소(.ics) 연동 · 자동 불러오기

    python3 tools/test_v171.py

확인하는 것
  A. 정적 — 버전 1.7.1 / versionCode 45 / sw 캐시 1.7.1 · docs 사본 일치 · 공개 파일에 비밀값 없음
     · 설정 화면 문구(구글 캘린더 비공개 주소 (.ics) · 만료 없음 / 저장 및 불러오기 /
       설정 페이지 열기 / 1·2·3 안내: 데스크톱 보기 → 내 캘린더의 설정 → 캘린더 통합 → iCal 형식의 비공개 주소)
     · PC 서버 /api/ics · 10MB 제한 · http/https 제한
  B. iCal 파서 — 줄바꿈 접힘 해제(공백·탭) · \\n \\, \\; 이스케이프 · 종일 일정 배타적 종료일 -1일
     · TZID=Asia/Seoul / UTC(Z) → 한국 시간(KST, 기기 시간대와 무관) · RRULE(매주·매월·매년·INTERVAL·COUNT·UNTIL)
     · EXDATE · RECURRENCE-ID 변경 · STATUS:CANCELLED 제외 · VALARM 무시
  C. PC /api/ics 프록시 — http iCal 불러오기 · 주소 화이트리스트(file/ftp/javascript/비-iCal 거부)
     · 404 전달 · 10MB 초과 거부 · 남의 출처(Origin) 차단
  D. 저장 및 불러오기 (PC) — [저장 및 불러오기] → 다이어리 일정(day.schedules)에 반영
     · 같은 날 이미 있는 (시간|제목) 은 중복으로 넣지 않음 · 두 번째 불러오기 중복 0
     · 일간·주간·월간 달력에 표시 · .ics 주소는 localStorage 에만 (백업 JSON·GitHub 동기화 파일에 없음)
     · GitHub 동기화로 다른 기기가 '일정 데이터'는 받음
     · 앱을 다시 열면 6시간이 지났을 때 자동으로 불러옴
  E. Android 경로 — NurungjiBridge.http 로 직접 GET (CORS 없음 · /api/ics 안 거침)
  F. iPad 웹 — 브라우저 직접 fetch 가 CORS 로 막히면 안내 문구
  G. 화면 — 폰 360 · 390 / 아이패드 1024 / PC 1440 가로 넘침 없음 + 스크린샷(안내 포함)
"""
import http.server
import json
import os
import pathlib
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

PWLIBS = "/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(PWLIBS):
    os.environ["LD_LIBRARY_PATH"] = PWLIBS + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
DESKTOP = ROOT / "desktop"
OUT = ROOT / "preview_run" / "v171"
PKG = OUT / "누룽지 다이어리 PC"
SHOT = OUT

sys.path.insert(0, str(ROOT / "tools"))
import test_v170 as t170  # noqa: E402  (가짜 GitHub + route_handler 재사용)

ICS_TOKEN = "SECRET-ICS-TOKEN-7c3a"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()
BASE = "http://127.0.0.1:%d/" % PORT
ICS_PORT = free_port()
WEB_PORT = free_port()


class Checker:
    def __init__(self):
        self.pass_n = 0
        self.fail = []

    def ok(self, cond, name, detail=""):
        if cond:
            self.pass_n += 1
            print("  ✓ " + name)
        else:
            self.fail.append(name + (" — " + detail if detail else ""))
            print("  ✗ " + name + (" — " + detail if detail else ""))
        return cond

    def summary(self):
        total = self.pass_n + len(self.fail)
        print("\n결과: %d/%d 통과" % (self.pass_n, total))
        for f in self.fail:
            print("  실패:", f)
        return 1 if self.fail else 0


# ---------------------------------------------------------------- 가짜 iCal 서버
ICS_OK_TEXT = "\r\n".join([
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Google Inc//Google Calendar 70.9054//EN",
    "BEGIN:VEVENT",
    "UID:ev-meet@google.com",
    "DTSTART;TZID=Asia/Seoul:20261218T090000",
    "DTEND;TZID=Asia/Seoul:20261218T100000",
    "SUMMARY:아침 회의",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:ev-trip@google.com",
    "DTSTART;VALUE=DATE:20261219",
    "DTEND;VALUE=DATE:20261221",
    "SUMMARY:제주 여행",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:ev-check@google.com",
    "DTSTART;TZID=Asia/Seoul:20270105T143000",
    "RRULE:FREQ=WEEKLY;COUNT=3",
    "SUMMARY:정기 점검",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:ev-cancel@google.com",
    "DTSTART;TZID=Asia/Seoul:20261222T100000",
    "STATUS:CANCELLED",
    "SUMMARY:취소된 일정",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:ev-utc@google.com",
    "DTSTART:20261217T233000Z",
    "SUMMARY:UTC 일정",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
]).encode("utf-8")
ICS_BIG = b"BEGIN:VCALENDAR\r\n" + (b"X" * (10 * 1024 * 1024 + 64)) + b"\r\nEND:VCALENDAR\r\n"
ICS_REQUESTS = []


class FakeICS(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ICS_REQUESTS.append(self.path)
        if self.path.startswith("/calendar/ical/%s/basic.ics" % ICS_TOKEN):
            body = ICS_OK_TEXT
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/calendar/big.ics":
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Length", str(len(ICS_BIG)))
            self.end_headers()
            try:
                self.wfile.write(ICS_BIG)
            except Exception:
                pass
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, *a):
        pass


class ThreadingTCP(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


ICS_SRV = ThreadingTCP(("127.0.0.1", ICS_PORT), FakeICS)
threading.Thread(target=ICS_SRV.serve_forever, daemon=True).start()
ICS_URL = "http://127.0.0.1:%d/calendar/ical/%s/basic.ics" % (ICS_PORT, ICS_TOKEN)


# ---------------------------------------------------------------- 페이지 도우미
SEED_DAY = """async ({ date, schedules }) => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const day = {
    date, weather: null, temp: '', shift: null, mood: '', moods: [], memo: '',
    schedules: schedules || [], photos: [], journal: [],
    meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
    meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
    shopping: [],
    account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
    evCharge: '', updatedAt: Date.now()
  };
  await new Promise(res => {
    const t = db.transaction('days', 'readwrite');
    t.objectStore('days').put(day); t.oncomplete = res;
  });
  db.close();
  return true;
}"""

READ_DAYS = """async () => {
  const db = await new Promise((res, rej) => {
    const q = indexedDB.open('nurungji-diary');
    q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error);
  });
  const days = await new Promise(res => {
    const q = db.transaction('days').objectStore('days').getAll();
    q.onsuccess = () => res(q.result || []);
  });
  db.close();
  const out = {};
  for (const d of days) {
    out[d.date] = (d.schedules || []).map(s => ({ time: s.time || '', title: s.title || '', src: s.src || '', done: !!s.done }));
  }
  return out;
}"""

PARSE_JS = """({ text, from, to }) => {
  const T = window.NurungjiTest;
  const ev = T.parseICSEvents(text);
  const occ = T.expandICSEvents(ev, from, to);
  const u = T.unfoldICS('BEGIN:VCALENDAR\\r\\nX:hello\\r\\n world\\r\\n\\ttab\\r\\nEND:VCALENDAR\\r\\n');
  return {
    events: ev.map(e => ({
      uid: e.uid, summary: e.summary, date: e.start.date, time: e.start.time,
      allDay: e.allDay, status: e.status,
      rrule: e.rrule ? e.rrule.freq : '', spanDays: e.spanDays || 1, endIncl: e.endDateIncl || ''
    })),
    occ: occ.map(o => ({ date: o.date, time: o.time, title: o.title, allDay: o.allDay })),
    unfolded: u,
    decoded: T.decodeICSText('a\\\\,b\\\\;c\\\\nd\\\\\\\\e')
  };
}"""

# 파서 확인용 종합 .ics (구글 캘린더 비공개 주소에 흔한 모양)
ICS_CASES = "\r\n".join([
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Google Inc//Google Calendar 70.9054//EN",
    "BEGIN:VTIMEZONE",
    "TZID:Asia/Seoul",
    "BEGIN:STANDARD",
    "DTSTART:19700101T000000",
    "TZOFFSETFROM:+0900",
    "TZOFFSETTO:+0900",
    "END:STANDARD",
    "END:VTIMEZONE",
    "BEGIN:VEVENT",
    "UID:fold@google.com",
    "DTSTART;TZID=Asia/Seoul:20261220T100000",
    "DTEND;TZID=Asia/Seoul:20261220T110000",
    "SUMMARY:아주 긴 제목이 줄",
    " 바뀌어 접혔습니다",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:esc@google.com",
    "DTSTART;VALUE=DATE:20261221",
    "SUMMARY:회의\\, 자료\\; 확인\\n둘째 줄",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:allday@google.com",
    "DTSTART;VALUE=DATE:20261224",
    "DTEND;VALUE=DATE:20261226",
    "SUMMARY:크리스마스 휴가",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:allday2@google.com",
    "DTSTART;VALUE=DATE:20261231",
    "DTEND;VALUE=DATE:20270101",
    "SUMMARY:송년회",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:utc1@google.com",
    "DTSTART:20261218T003000Z",
    "SUMMARY:UTC 새벽 일정",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:utc2@google.com",
    "DTSTART:20261217T233000Z",
    "SUMMARY:UTC 자정 넘김",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:seoul@google.com",
    "DTSTART;TZID=Asia/Seoul:20261218T183000",
    "SUMMARY:서울 저녁 일정",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:float@google.com",
    "DTSTART:20261218T091500",
    "SUMMARY:시간대 없는 일정",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:weekly@google.com",
    "DTSTART;TZID=Asia/Seoul:20261201T090000",
    "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4",
    "SUMMARY:주간회의",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:weekly@google.com",
    "RECURRENCE-ID;TZID=Asia/Seoul:20261202T090000",
    "DTSTART;TZID=Asia/Seoul:20261202T110000",
    "SUMMARY:주간회의(시간변경)",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:weekly@google.com",
    "RECURRENCE-ID;TZID=Asia/Seoul:20261207T090000",
    "DTSTART;TZID=Asia/Seoul:20261207T090000",
    "STATUS:CANCELLED",
    "SUMMARY:주간회의",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:monthly@google.com",
    "DTSTART;TZID=Asia/Seoul:20260115T140000",
    "RRULE:FREQ=MONTHLY;BYMONTHDAY=15;UNTIL=20261231T235959Z",
    "SUMMARY:월례회의",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:yearly@google.com",
    "DTSTART;VALUE=DATE:20200308",
    "RRULE:FREQ=YEARLY",
    "SUMMARY:결혼기념일",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:biweekly@google.com",
    "DTSTART;TZID=Asia/Seoul:20261204T083000",
    "RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=FR;COUNT=3",
    "SUMMARY:격주 금요일 미팅",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:daily@google.com",
    "DTSTART;TZID=Asia/Seoul:20261201T080000",
    "RRULE:FREQ=DAILY;COUNT=5",
    "EXDATE;TZID=Asia/Seoul:20261203T080000",
    "SUMMARY:아침운동",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:until@google.com",
    "DTSTART;TZID=Asia/Seoul:20261203T073000",
    "RRULE:FREQ=DAILY;UNTIL=20261204T000000Z",
    "SUMMARY:마감 전 일정",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:cancel@google.com",
    "DTSTART;TZID=Asia/Seoul:20261222T090000",
    "STATUS:CANCELLED",
    "SUMMARY:취소된 일정",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "UID:alarm@google.com",
    "DTSTART;TZID=Asia/Seoul:20261223T110000",
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "TRIGGER:-PT30M",
    "SUMMARY:알람 제목(이러면 안 됨)",
    "END:VALARM",
    "SUMMARY:알람 있는 일정",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
])


def build_package():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    subprocess.run([sys.executable, str(DESKTOP / "build_pc.py"), "--out", str(OUT)],
                   check=True, cwd=str(DESKTOP), stdout=subprocess.DEVNULL)


def start_server():
    proc = subprocess.Popen([sys.executable, "server.py", "--no-open", "--port", str(PORT), "--mock"],
                            cwd=str(PKG), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            with urllib.request.urlopen(BASE + "api/info", timeout=1) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.25)
    proc.terminate()
    raise SystemExit("서버가 뜨지 않았습니다")


def post_json(url, obj, headers=None):
    data = json.dumps(obj).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def static_checks(c):
    print("· A. 정적")
    srv = (DESKTOP / "server.py").read_text(encoding="utf-8")
    sync = (WWW / "sync.js").read_text(encoding="utf-8")
    app = (WWW / "app.js").read_text(encoding="utf-8")
    idx = (WWW / "index.html").read_text(encoding="utf-8")
    sw = (WWW / "sw.js").read_text(encoding="utf-8")
    gradle = (ROOT / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    bpc = (DESKTOP / "build_pc.py").read_text(encoding="utf-8")
    # 버전은 build_pc.py 한 곳에서 읽는다 (v1.7.2 이후 패치 번호가 올라가도 이 점검이 그대로 통과)
    mver = re.search(r'VERSION = "([\d.]+)"', bpc)
    ver = mver.group(1) if mver else ""
    mg = re.search(r'versionCode = (\d+)', gradle)
    c.ok(bool(ver) and ('APP_VERSION = "%s"' % ver) in srv, "server.py 버전 %s" % ver)
    c.ok(("const VERSION = '%s';" % ver) in sync, "sync.js 버전 %s" % ver)
    c.ok(('VERSION = "%s"' % ver) in bpc, "build_pc.py 버전 %s" % ver)
    c.ok(('versionName = "%s"' % ver) in gradle and mg is not None and int(mg.group(1)) >= 45,
         "앱 versionName %s · versionCode %s(>=45)" % (ver, mg.group(1) if mg else "?"))
    c.ok(("?v=%s" % ver) in idx, "index.html 자산 버전 %s" % ver)
    c.ok(("nurungji-diary-%s" % ver) in sw, "sw.js 캐시 %s" % ver)
    c.ok(("return v || '%s'" % ver) in app, "app.js 기본 버전 %s" % ver)
    for f in ("sync.js", "app.js", "index.html", "sw.js", "styles.css"):
        same = (ROOT / "docs" / f).read_text(encoding="utf-8") == (WWW / f).read_text(encoding="utf-8")
        c.ok(same, "docs/%s 가 앱 자산과 같다" % f)
    c.ok((DESKTOP / "sync.js").read_text(encoding="utf-8") == sync, "desktop/sync.js 가 앱 자산과 같다")

    # 공개 파일에 개인 정보·토큰이 없어야 한다
    bad = []
    for p in list(ROOT.glob("app/src/main/assets/www/*")) + list(ROOT.glob("docs/*")) + \
             [ROOT / "desktop" / "server.py", ROOT / "desktop" / "build_pc.py", ROOT / "README.md"]:
        if not p.is_file() or p.suffix.lower() not in (".js", ".html", ".py", ".md", ".json", ".css"):
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        if (re.search(r"GOCSPX-[A-Za-z0-9_-]{15,}", t) or re.search(r"ghp_[A-Za-z0-9]{25,}", t)
                or re.search(r"github_pat_[A-Za-z0-9_]{20,}", t)):
            bad.append(str(p.relative_to(ROOT)))
    c.ok(not bad, "공개 파일에 보안 비밀·토큰 없음", ",".join(bad))

    # 설정 화면 UI 문구 (요구사항 + 사용자 요청 1·2·3 안내 · 설정 페이지 열기)
    c.ok("구글 캘린더 비공개 주소 (.ics) · 만료 없음" in idx, "입력 칸 이름: 구글 캘린더 비공개 주소 (.ics) · 만료 없음")
    c.ok("저장 및 불러오기" in idx, "[저장 및 불러오기] 버튼")
    c.ok("설정 페이지 열기" in idx, "[설정 페이지 열기] 버튼")
    c.ok("https://calendar.google.com/calendar/u/0/r/settings" in idx, "캘린더 설정 페이지 주소")
    c.ok("iCal 형식의 비공개 주소" in idx and "캘린더 통합" in idx and "데스크톱" in idx,
         "1·2·3 안내: 데스크톱 보기 → 내 캘린더 설정 → 캘린더 통합 → iCal 형식의 비공개 주소")
    c.ok('id="icsUrl"' in idx and "icsUrlShow" in idx and "icsSaveFetch" in idx and "icsFetchNow" in idx
         and "icsClear" in idx, "주소 입력·보기·저장/불러오기·지우기 버튼 id")
    c.ok("이 기기 안에만" in idx, "주소는 이 기기 안에만 저장된다는 안내")

    # PC 서버 /api/ics
    c.ok('"/api/ics"' in srv and "def _ics(" in srv, "server.py /api/ics 프록시")
    c.ok("ICS_MAX_BYTES = 10 * 1024 * 1024" in srv, "server.py 10MB 제한 상수")
    c.ok('p.scheme not in ("http", "https")' in srv, "server.py http/https 주소만 허용")
    c.ok("urllib.request.urlopen" in srv.split("def _ics(")[1].split("def _update_unavailable")[0],
         "server.py _ics 가 urllib.request 로 불러온다")

    # 앱 파서·주소 불러오기
    c.ok("function parseICSEvents" in app and "function expandICSEvents" in app, "VCALENDAR/VEVENT 파서")
    c.ok("function unfoldICS" in app, "줄바꿈 접힘(unfolding) 처리")
    c.ok("icsAddDate(end.date, -1)" in app, "종일 일정 DTEND 배타적 종료일 -1일")
    c.ok("function parseRRule" in app, "RRULE 반복 파서")
    c.ok("function syncICSFromUrl" in app and "function icsFetchText" in app, ".ics 주소 불러오기")
    c.ok("Bridge.http" in app and "if (hasBridge)" in app, "Android: NurungjiBridge.http 경로")
    c.ok("fetch('/api/ics'" in app, "PC: /api/ics 프록시 호출")
    c.ok("iPad 웹에서는 보안상 직접 읽기가 막힐 수 있어, 폰/PC에서 불러온 일정이 GitHub 동기화로 함께 보입니다" in app,
         "iPad 웹 CORS 안내 문구")
    c.ok("icsUrl" in app and "localStorage" in app, ".ics 주소는 localStorage(설정)에만")


def parser_checks(page, c):
    print("\n· B. iCal 파서")
    r = page.evaluate(PARSE_JS, {"text": ICS_CASES, "from": "2026-01-01", "to": "2027-12-31"})
    ev = {e["uid"]: e for e in r["events"] if not e["uid"].startswith("weekly")}
    occ = r["occ"]

    def dates(title, time=None):
        return [o["date"] for o in occ if o["title"] == title and (time is None or o["time"] == time)]

    def times(title):
        return [(o["date"], o["time"]) for o in occ if o["title"] == title]

    # 줄바꿈 접힘 (CRLF + 선행 공백/탭)
    c.ok(r["unfolded"][1] == "X:helloworldtab", "unfoldICS: CRLF + 공백·탭으로 접힌 줄을 이어 붙인다",
         str(r["unfolded"]))
    c.ok(ev["fold@google.com"]["summary"] == "아주 긴 제목이 줄바뀌어 접혔습니다",
         "SUMMARY 줄바꿈 접힘 해제", ev["fold@google.com"]["summary"])

    # 이스케이프
    c.ok(r["decoded"] == "a,b;c\nd\\e", "decodeICSText: \\, \\; \\n \\\\ 해제", repr(r["decoded"]))
    c.ok(ev["esc@google.com"]["summary"] == "회의, 자료; 확인 둘째 줄",
         "SUMMARY 이스케이프 해제 + 줄바꿈은 공백으로", ev["esc@google.com"]["summary"])

    # 종일 일정 · 배타적 종료일 -1일
    c.ok(ev["allday@google.com"]["allDay"] and ev["allday@google.com"]["date"] == "2026-12-24",
         "VALUE=DATE 종일 일정 인식")
    c.ok(ev["allday@google.com"]["endIncl"] == "2026-12-25", "종일 DTEND 배타적 종료일 -1일 (26 → 25)",
         ev["allday@google.com"]["endIncl"])
    c.ok(dates("크리스마스 휴가") == ["2026-12-24", "2026-12-25"],
         "종일 일정이 24·25 에만 놓이고 26 에는 안 놓인다", str(dates("크리스마스 휴가")))
    c.ok(dates("송년회") == ["2026-12-31"], "12/31~1/1 종일 일정은 12/31 하루만", str(dates("송년회")))
    c.ok("2027-01-01" not in dates("송년회"), "배타적 종료일(1/1)에는 일정이 없다")

    # 시간대 → 한국 시간(KST)
    c.ok(times("UTC 새벽 일정") == [("2026-12-18", "09:30")], "UTC 00:30Z → 한국 09:30",
         str(times("UTC 새벽 일정")))
    c.ok(times("UTC 자정 넘김") == [("2026-12-18", "08:30")], "UTC 23:30Z → 다음 날 한국 08:30",
         str(times("UTC 자정 넘김")))
    c.ok(times("서울 저녁 일정") == [("2026-12-18", "18:30")], "TZID=Asia/Seoul 18:30 그대로")
    c.ok(times("시간대 없는 일정") == [("2026-12-18", "09:15")], "시간대 없는(DTSTART 09:15) 일정은 그대로 09:15")

    # RRULE 반복
    c.ok(times("주간회의(시간변경)") == [("2026-12-02", "11:00")],
         "RECURRENCE-ID 변경 일정이 그 회차를 대신한다", str(times("주간회의(시간변경)")))
    weekly = sorted(times("주간회의"))
    c.ok(weekly == [("2026-12-09", "09:00"), ("2026-12-14", "09:00")],
         "FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4 — 취소된 회차(RECURRENCE-ID CANCELLED) 제외", str(weekly))
    c.ok(len(dates("월례회의")) == 12 and dates("월례회의")[0] == "2026-01-15" and dates("월례회의")[-1] == "2026-12-15",
         "FREQ=MONTHLY;BYMONTHDAY=15;UNTIL(UTC) → 2026년 12회", str(len(dates("월례회의"))))
    c.ok("2027-01-15" not in dates("월례회의"), "UNTIL 이후(2027-01-15)는 만들지 않는다")
    c.ok(dates("결혼기념일") == ["2026-03-08", "2027-03-08"], "FREQ=YEARLY (종일) 3/8 → 2026·2027",
         str(dates("결혼기념일")))
    c.ok(dates("격주 금요일 미팅") == ["2026-12-04", "2026-12-18", "2027-01-01"],
         "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR;COUNT=3", str(dates("격주 금요일 미팅")))
    c.ok(dates("아침운동") == ["2026-12-01", "2026-12-02", "2026-12-04", "2026-12-05"],
         "FREQ=DAILY;COUNT=5 + EXDATE 제외", str(dates("아침운동")))
    c.ok(dates("마감 전 일정") == ["2026-12-03", "2026-12-04"],
         "FREQ=DAILY;UNTIL(UTC) → 마감 전 2일만", str(dates("마감 전 일정")))

    # 제외 · 무시
    c.ok("취소된 일정" not in [o["title"] for o in occ], "STATUS:CANCELLED 제외")
    c.ok(dates("알람 있는 일정") == ["2026-12-23"] and "알람 제목(이러면 안 됨)" not in [e["summary"] for e in r["events"]],
         "VALARM 안쪽 SUMMARY 는 일정 제목이 아니다")

    # 기기 시간대와 무관하게 KST — (UTC 시간대 대조는 main 에서)
    return r


def proxy_checks(c):
    print("\n· C. PC /api/ics 프록시")
    code, body = post_json(BASE + "api/ics", {"url": ICS_URL})
    j = json.loads(body)
    c.ok(code == 200 and j.get("status") == 200 and "BEGIN:VCALENDAR" in (j.get("body") or ""),
         "/api/ics → iCal 본문을 돌려준다", str(j)[:120])
    c.ok(j.get("bytes") == len(ICS_OK_TEXT), "bytes 가 실제 길이와 같다")
    c.ok(any(("ical/%s" % ICS_TOKEN) in p for p in ICS_REQUESTS), "PC 서버가 실제로 .ics 주소를 요청했다")

    for bad in ("file:///etc/passwd", "ftp://example.com/cal.ics", "javascript:alert(1)",
                "http://127.0.0.1:%d/notics" % ICS_PORT, "data:text/calendar,BEGIN:VCALENDAR"):
        _, b = post_json(BASE + "api/ics", {"url": bad})
        jj = json.loads(b)
        c.ok(jj.get("status") == 0 and bool(jj.get("error")), "허용되지 않은 주소 거부: %s" % bad[:44],
             str(jj)[:100])

    _, b = post_json(BASE + "api/ics", {"url": "http://127.0.0.1:%d/calendar/ical/missing.ics" % ICS_PORT})
    jj = json.loads(b)
    c.ok(jj.get("status") == 404 and "404" in (jj.get("error") or ""), "없는 주소(404)는 이유를 그대로 전한다",
         str(jj)[:100])

    _, b = post_json(BASE + "api/ics", {"url": "http://127.0.0.1:%d/calendar/big.ics" % ICS_PORT})
    jj = json.loads(b)
    c.ok(jj.get("status") == 413 and "10MB" in (jj.get("error") or ""), "10MB 넘는 .ics 거부", str(jj)[:100])

    # 다른 웹사이트(Origin)가 부르지 못하게 (기존 CSRF 방지)
    try:
        code_o, _ = post_json(BASE + "api/ics", {"url": ICS_URL}, headers={"Origin": "https://evil.example"})
    except Exception as e:
        code_o = str(e)
    c.ok(code_o == 403, "/api/ics 도 다른 출처(Origin) 요청은 403", str(code_o))


def open_settings_and_scroll(page):
    page.click("#settingsBtn")
    page.wait_for_timeout(600)


def scroll_to_ics(page, extra=0):
    page.evaluate("""(extra) => {
      window.scrollTo(0, 0);
      const body = document.querySelector('#settingsModal .sheet-body');
      const s = document.querySelector('#icsUrlSect');
      if (body && s) body.scrollTop = body.scrollTop + (s.getBoundingClientRect().top - body.getBoundingClientRect().top) - 8 + extra;
    }""", extra)
    page.wait_for_timeout(300)


def overflow_of(page, sel="#icsUrlSect"):
    return page.evaluate("""(sel) => {
      const el = document.querySelector(sel);
      if (!el) return { w: 0, over: ['none'] };
      const box = el.getBoundingClientRect();
      const wide = [...el.querySelectorAll('*')].filter(n => {
        const r = n.getBoundingClientRect();
        return r.width > 0 && (r.right > box.right + 1.5 || r.left < box.left - 1.5);
      });
      return { w: Math.round(box.width), over: wide.slice(0, 3).map(n => n.id || n.className || n.tagName) };
    }""", sel)


def main():
    c = Checker()
    static_checks(c)

    print("\n· 빌드 · 서버")
    build_package()
    proc = start_server()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ---------- B. 파서 (폰 크기 · 서울 시간대) ----------
            phone = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                        timezone_id="Asia/Seoul").new_page()
            errs = []
            phone.on("pageerror", lambda e: errs.append(str(e)))
            phone.set_default_timeout(90000)
            phone.goto(BASE, wait_until="networkidle")
            phone.wait_for_timeout(1500)

            res = parser_checks(phone, c)

            # 다른 시간대(UTC) 브라우저에서도 한국 시간으로 같게 나오는지
            utc_page = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                           timezone_id="UTC").new_page()
            utc_page.goto(BASE, wait_until="networkidle")
            utc_page.wait_for_timeout(1200)
            r_utc = utc_page.evaluate(PARSE_JS, {"text": ICS_CASES, "from": "2026-01-01", "to": "2027-12-31"})
            utc_same = [o for o in r_utc["occ"] if o["title"] in ("UTC 새벽 일정", "UTC 자정 넘김", "서울 저녁 일정")]
            c.ok(sorted((o["date"], o["time"]) for o in utc_same) ==
                 [("2026-12-18", "08:30"), ("2026-12-18", "09:30"), ("2026-12-18", "18:30")],
                 "기기 시간대를 UTC 로 바꿔도 한국 시간(09:30/08:30/18:30)으로 같다",
                 str([(o["date"], o["time"]) for o in utc_same]))
            utc_page.close()

            # ---------- C. PC /api/ics 프록시 ----------
            proxy_checks(c)

            # ---------- D. 저장 및 불러오기 (PC 화면) ----------
            print("\n· D. 저장 및 불러오기 · 중복 제거 · 주소 비밀 유지")
            # 미리 있던 같은 일정 — 불러오기 때 중복으로 들어가면 안 된다
            phone.evaluate(SEED_DAY, {"date": "2026-12-18",
                                      "schedules": [{"id": "seed1", "time": "09:00", "title": "아침 회의", "done": False, "src": "local"}]})
            open_settings_and_scroll(phone)
            c.ok(phone.locator("#icsUrlSect").is_visible(), "설정 화면에 구글 캘린더 .ics 카드가 보인다")
            c.ok(phone.locator("#icsUrlShow").is_visible() and phone.locator("#icsSaveFetch").is_visible()
                 and phone.locator("#icsFetchNow").is_visible() and phone.locator("#icsClear").is_visible(),
                 "주소 보기 · 저장 및 불러오기 · 지금 불러오기 · 지우기 버튼이 보인다")
            c.ok(phone.get_attribute("#icsUrl", "type") == "password", "주소 칸은 기본 가려짐(password)")
            phone.click("#icsUrlShow")
            phone.wait_for_timeout(150)
            c.ok(phone.get_attribute("#icsUrl", "type") == "text", "👁 보기 → 주소가 보인다")
            phone.click("#icsUrlShow")
            phone.wait_for_timeout(100)
            c.ok(phone.get_attribute("#icsSettingsLink", "href") ==
                 "https://calendar.google.com/calendar/u/0/r/settings", "설정 페이지 열기 링크 주소")
            howto = phone.locator("#icsUrlHowto li").all_inner_texts()
            c.ok(len(howto) == 3 and "데스크톱" in howto[0] and "캘린더 통합" in howto[1]
                 and "iCal 형식의 비공개 주소" in howto[1] and "저장 및 불러오기" in howto[2],
                 "입력 칸 아래 1·2·3 안내 문구", " / ".join(howto)[:160])

            phone.fill("#icsUrl", ICS_URL)
            phone.click("#icsSaveFetch")
            phone.wait_for_function("() => window.NurungjiTest.icsState().lastFetchAt > 0", timeout=20000)
            phone.wait_for_timeout(400)
            st = phone.evaluate("() => window.NurungjiTest.icsState()")
            c.ok(st["url"] == ICS_URL, "주소가 이 기기 설정(localStorage)에 저장됐다")
            c.ok(st["lastCount"] == 7 and st["lastAdded"] == 6 and not st["lastError"],
                 "불러온 일정 7개 중 새로 더한 것 6개 (이미 있던 09:00 아침 회의 1개는 중복 제외)",
                 str(st))
            c.ok("마지막 불러오기" in phone.locator("#icsUrlState").inner_text(),
                 "상태 줄에 마지막 불러오기 표시", phone.locator("#icsUrlState").inner_text())

            days = phone.evaluate(READ_DAYS)
            d18 = days.get("2026-12-18", [])
            meet = [s for s in d18 if s["title"] == "아침 회의"]
            c.ok(len(meet) == 1 and meet[0]["src"] == "local",
                 "이미 있던 같은 (시간|제목) 은 중복으로 넣지 않는다", str(d18))
            c.ok(any(s["title"] == "제주 여행" and s["src"] == "icsurl" for s in days.get("2026-12-19", [])),
                 "종일 일정 12-19 에 반영 (src=icsurl)")
            c.ok(any(s["title"] == "제주 여행" for s in days.get("2026-12-20", [])), "종일 일정 12-20 에 반영")
            c.ok("2026-12-21" not in days or not any(s["title"] == "제주 여행" for s in days["2026-12-21"]),
                 "배타적 종료일 12-21 에는 제주 여행이 없다", str(days.get("2026-12-21")))
            c.ok(any(s["time"] == "08:30" and s["title"] == "UTC 일정" for s in days.get("2026-12-18", [])),
                 "UTC 일정(12-17 23:30Z)이 12-18 08:30 (KST) 으로 반영", str(days.get("2026-12-18")))
            for dt in ("2027-01-05", "2027-01-12", "2027-01-19"):
                c.ok(any(s["time"] == "14:30" and s["title"] == "정기 점검" for s in days.get(dt, [])),
                     "반복 일정 정기 점검 %s 14:30 반영" % dt, str(days.get(dt)))
            all_titles = [s["title"] for arr in days.values() for s in arr]
            c.ok("취소된 일정" not in all_titles, "STATUS:CANCELLED 는 들어오지 않는다")

            # 두 번째 불러오기 → 중복 0
            t0 = st["lastFetchAt"]
            phone.click("#icsFetchNow")
            phone.wait_for_function("(t) => window.NurungjiTest.icsState().lastFetchAt > t", arg=t0, timeout=20000)
            phone.wait_for_timeout(300)
            st2 = phone.evaluate("() => window.NurungjiTest.icsState()")
            c.ok(st2["lastAdded"] == 0 and st2["lastCount"] == 7,
                 "다시 불러와도 중복으로 더하지 않는다 (새로 0개)", str(st2))
            days2 = phone.evaluate(READ_DAYS)
            c.ok(days2 == days, "다시 불러온 뒤 일정 목록이 그대로다")

            # 일간 · 주간 · 월간 달력에 보인다
            phone.click('[data-close="settingsModal"]')
            phone.wait_for_timeout(300)
            phone.wait_for_function("() => { const t = document.querySelector('#toast'); return !t || t.classList.contains('hidden'); }", timeout=9000)
            phone.evaluate("() => window.NurungjiTest.openDay('2026-12-19')")
            phone.wait_for_timeout(700)
            day_text = phone.locator("#scheduleList").inner_text()
            c.ok("제주 여행" in day_text, "일간 화면 그날 스케줄에 제주 여행이 보인다", day_text[:80].replace("\n", " "))
            c.ok("캘린더" in day_text, "불러온 일정에 '캘린더' 표시")
            phone.evaluate("() => { const el = document.querySelector('#scheduleList'); if (el) el.scrollIntoView({ block: 'center' }); }")
            phone.wait_for_timeout(350)
            phone.screenshot(path=str(SHOT / "v171_phone_day_ics.png"))

            phone.click('.tab[data-view="week"]')
            phone.wait_for_timeout(500)
            phone.evaluate("() => window.NurungjiTest.goWeekOf('2026-12-17')")
            phone.wait_for_timeout(900)
            wk = phone.evaluate("() => (document.querySelector('#wdPage') || document.body).innerText")
            c.ok("제주 여행" in wk, "주간 종이 다이어리에 불러온 일정이 보인다")
            phone.click('.tab[data-view="month"]')
            phone.wait_for_timeout(500)
            phone.evaluate("() => window.NurungjiTest.monthGo('2026-12')")
            phone.wait_for_timeout(700)
            phone.wait_for_function("() => { const t = document.querySelector('#toast'); return !t || t.classList.contains('hidden'); }", timeout=9000)
            mt = phone.evaluate("() => document.querySelector('#monthView').innerText")
            c.ok("제주 여행" in mt, "월간 달력(폰: 이 달 기록)에 제주 여행이 보인다", mt[:80].replace("\n", " "))
            c.ok("취소된 일정" not in (phone.evaluate("() => document.querySelector('#monthView').innerText")), "월간 달력에 취소된 일정 없음")
            phone.screenshot(path=str(SHOT / "v171_phone_month_ics.png"))
            phone.evaluate("() => window.NurungjiTest.monthGo('2027-01')")
            phone.wait_for_timeout(700)
            mt2 = phone.evaluate("() => document.querySelector('#monthView').innerText")
            c.ok("정기 점검" in mt2, "월간 달력 2027-01 에 반복 일정 정기 점검이 보인다", mt2[:80].replace("\n", " "))
            # 넓은 화면(아이패드·PC)에서는 날짜 칸 안에 직접 보인다
            phone.set_viewport_size({"width": 1024, "height": 1366})
            phone.wait_for_timeout(400)
            phone.evaluate("() => window.NurungjiTest.monthGo('2027-01')")
            phone.wait_for_timeout(600)
            cell2 = phone.evaluate("() => window.NurungjiTest.monthCellText('2027-01-05')")
            c.ok(cell2 is not None and "정기 점검" in cell2, "넓은 화면 월간 달력 2027-01-05 칸에 정기 점검이 보인다",
                 str(cell2)[:100])
            phone.set_viewport_size({"width": 390, "height": 844})
            phone.wait_for_timeout(300)
            phone.click('.tab[data-view="week"]')
            phone.wait_for_timeout(400)

            # 주소는 기기 안에만 — 백업 JSON · GitHub 동기화 파일에 없다
            bk = phone.evaluate("async () => JSON.stringify(await window.NurungjiTest.buildBackup())")
            c.ok(ICS_TOKEN not in bk, "백업 JSON(buildBackup)에 .ics 주소가 없다")
            saved = phone.evaluate("() => localStorage.getItem('nurungji.settings.v1') || ''")
            c.ok(ICS_TOKEN in saved, ".ics 주소는 localStorage(이 기기 설정)에 있다")

            # GitHub 동기화 — 저장소에 URL 은 없고, 일정 데이터는 올라간다
            print("\n· D-2. GitHub 동기화 — URL 은 안 올라가고 일정은 올라간다")
            t170.FAKE.reset()
            phone.route("https://api.github.com/**", t170.route_handler)
            phone.evaluate("""() => {
              const s = window.NurungjiSync.settings();
              s.ghToken = 'ghp_goodtoken'; s.ghRepo = ''; s.ghLogin = ''; s.provider = 'github';
              s.ghNeedsConnect = false; s.blockedUntil = 0; s.lastError = '';
              localStorage.setItem('nurungji.sync.v1', JSON.stringify(s));
            }""")
            phone.reload(wait_until="networkidle")
            phone.wait_for_timeout(1500)
            ok_conn = phone.evaluate("() => window.NurungjiSync.gh.connect()")
            phone.wait_for_timeout(400)
            r1 = phone.evaluate("() => window.NurungjiSync.sync({silent:true})")
            c.ok(bool(ok_conn) and bool(r1 and r1.get("ok")), "가짜 GitHub 비공개 저장소에 연결·동기화", str(r1))
            key = "ju78young/Nurungji-Diary-Sync"
            files = t170.FAKE.files(key)
            sync_text = files.get("nurungji_diary_sync.json", b"").decode("utf-8", "replace")
            c.ok("nurungji_diary_sync.json" in files, "동기화 파일이 만들어졌다")
            c.ok(ICS_TOKEN not in sync_text and "icsUrl" not in sync_text and "calendar.google.com/calendar/ical" not in sync_text,
                 "GitHub 동기화 파일에 .ics 주소가 없다 (icsUrl 없음)")
            body = json.loads(sync_text)
            d19 = next((d for d in body.get("days", []) if d.get("date") == "2026-12-19"), None)
            c.ok(bool(d19) and any(s.get("title") == "제주 여행" and s.get("src") == "icsurl" for s in d19.get("schedules", [])),
                 "불러온 일정 데이터는 동기화 파일에 함께 올라간다", str(d19)[:120] if d19 else "none")
            c.ok("ics" not in (body.get("prefs") or {}) and "icsUrl" not in json.dumps(body.get("prefs") or {}),
                 "동기화 prefs 에 .ics 주소 없음")

            # 다른 기기(새 컨텍스트) — 일정은 받고, .ics 주소는 없다
            pc2 = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR",
                                      timezone_id="Asia/Seoul").new_page()
            pc2_err = []
            pc2.on("pageerror", lambda e: pc2_err.append(str(e)))
            pc2.set_default_timeout(90000)
            pc2.route("https://api.github.com/**", t170.route_handler)
            pc2.goto(BASE, wait_until="networkidle")
            pc2.wait_for_timeout(1200)
            pc2.evaluate("""() => {
              const s = window.NurungjiSync.settings();
              s.ghToken = 'ghp_goodtoken'; s.ghRepo = 'ju78young/Nurungji-Diary-Sync'; s.ghLogin = ''; s.provider = 'github';
              localStorage.setItem('nurungji.sync.v1', JSON.stringify(s));
            }""")
            pc2.reload(wait_until="networkidle")
            pc2.wait_for_timeout(1500)
            pc2.evaluate("() => window.NurungjiSync.gh.connect()")
            r2 = pc2.evaluate("() => window.NurungjiSync.sync({silent:true})")
            c.ok(bool(r2 and r2.get("ok")), "다른 기기(PC2)가 같은 저장소와 동기화", str(r2))
            days_pc2 = pc2.evaluate(READ_DAYS)
            c.ok(any(s["title"] == "제주 여행" for s in days_pc2.get("2026-12-19", [])),
                 "다른 기기가 불러온 일정 데이터를 받았다 (GitHub 동기화)")
            st_pc2 = pc2.evaluate("() => window.NurungjiTest.icsState()")
            c.ok(st_pc2["url"] == "", "다른 기기에는 .ics 주소가 넘어오지 않는다(기기마다 따로)")

            # ---------- D-3. 앱을 열 때 자동으로 불러오기 (6시간 지났으면) ----------
            print("\n· D-3. 앱을 열 때 자동으로 불러오기")
            auto_ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                           timezone_id="Asia/Seoul")
            auto_ctx.add_init_script("""
              try {
                if (!localStorage.getItem('nurungji.settings.v1')) {
                  localStorage.setItem('nurungji.settings.v1', JSON.stringify({ icsUrl: %s, icsLastFetchAt: 0 }));
                }
              } catch (e) {}
            """ % json.dumps(ICS_URL))
            auto = auto_ctx.new_page()
            auto_err = []
            auto.on("pageerror", lambda e: auto_err.append(str(e)))
            auto.goto(BASE, wait_until="networkidle")
            auto.wait_for_function("() => window.NurungjiTest.icsState().lastFetchAt > 0", timeout=25000)
            auto.wait_for_timeout(400)
            auto_days = auto.evaluate(READ_DAYS)
            c.ok(any(s["title"] == "제주 여행" for s in auto_days.get("2026-12-19", [])),
                 "앱을 여는 것만으로 .ics 일정을 자동으로 불러왔다 (버튼 안 누름)")
            c.ok(any(s["title"] == "아침 회의" for s in auto_days.get("2026-12-18", [])),
                 "자동 불러오기에도 09:00 아침 회의가 들어왔다")
            auto_ctx.close()

            # ---------- E. Android 경로: NurungjiBridge.http ----------
            print("\n· E. Android — NurungjiBridge.http 로 직접 GET")
            import functools
            www_handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WWW))

            class QuietHTTP(http.server.ThreadingHTTPServer):
                daemon_threads = True
                allow_reuse_address = True

            webhttp = QuietHTTP(("127.0.0.1", 0), www_handler)
            BRIDGE_PORT = webhttp.server_address[1]
            threading.Thread(target=webhttp.serve_forever, daemon=True).start()
            BRIDGE_ICS_URL = "https://calendar.google.com/calendar/ical/xyz%s/basic.ics" % ICS_TOKEN
            bridge_ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                             timezone_id="Asia/Seoul")
            bridge_ctx.add_init_script("""
              window.__bridgeCalls = [];
              window.__icsText = %s;
              window.NurungjiBridge = {
                appVersion: function () { return '1.7.1'; },
                googleState: function () { return '{}'; },
                googleConnected: function () { return false; },
                setPhotoPickMode: function () {},
                http: function (id, clientId, method, url, headersJson, body) {
                  window.__bridgeCalls.push({ id: id, clientId: clientId, method: method, url: url, headersJson: headersJson, body: body });
                  setTimeout(function () { window.NurungjiNet.onResult(id, 200, window.__icsText); }, 15);
                }
              };
            """ % json.dumps(ICS_OK_TEXT.decode("utf-8")))
            bridge = bridge_ctx.new_page()
            bridge_err = []
            bridge.on("pageerror", lambda e: bridge_err.append(str(e)))
            bridge.route("https://api.github.com/**", lambda route: route.abort())
            reqs = []
            bridge.on("request", lambda req: reqs.append(req.url))
            bridge.goto("http://127.0.0.1:%d/index.html" % BRIDGE_PORT, wait_until="networkidle")
            bridge.wait_for_timeout(1500)
            bridge.click("#settingsBtn")
            bridge.wait_for_timeout(500)
            bridge.fill("#icsUrl", BRIDGE_ICS_URL)
            bridge.click("#icsSaveFetch")
            bridge.wait_for_function("() => (window.__bridgeCalls || []).length > 0", timeout=15000)
            bridge.wait_for_timeout(1200)
            calls = bridge.evaluate("() => window.__bridgeCalls")
            c.ok(len(calls) == 1 and calls[0]["method"] == "GET" and calls[0]["url"] == BRIDGE_ICS_URL,
                 "Android: NurungjiBridge.http(id, '', 'GET', 주소, 헤더, '') 로 부른다", str(calls)[:180])
            c.ok(calls and calls[0]["clientId"] == "", "Android: 구글 토큰 없이 직접 GET (clientId 빈 값)")
            c.ok(not any("/api/ics" in u for u in reqs), "Android: /api/ics 를 거치지 않는다")
            bridge_days = bridge.evaluate(READ_DAYS)
            c.ok(any(s["title"] == "제주 여행" for s in bridge_days.get("2026-12-19", [])),
                 "Android 경로로도 일정이 다이어리에 들어온다")
            c.ok(not bridge_err, "Android 경로 화면 JS 오류 없음", str(bridge_err[:2]))
            bridge_ctx.close()
            webhttp.shutdown()

            # ---------- F. iPad 웹: CORS 로 막히면 안내 ----------
            print("\n· F. iPad 웹 — CORS 차단 시 안내 문구")
            web_srv = QuietHTTP(("127.0.0.1", WEB_PORT), www_handler)
            threading.Thread(target=web_srv.serve_forever, daemon=True).start()
            web_host_browser = p.chromium.launch(args=["--host-resolver-rules=MAP diary.test 127.0.0.1"])
            www = web_host_browser.new_context(viewport={"width": 1024, "height": 1366}, locale="ko-KR",
                                               timezone_id="Asia/Seoul").new_page()
            www_err = []
            www.on("pageerror", lambda e: www_err.append(str(e)))
            www.route("https://api.github.com/**", lambda route: route.abort())
            www.goto("http://diary.test:%d/index.html" % WEB_PORT, wait_until="load")
            www.wait_for_function("() => document.body.classList.contains('web-mode')", timeout=15000)
            www.wait_for_timeout(800)
            c.ok("web-mode" in (www.evaluate("() => document.body.className")), "iPad 웹 모드로 열렸다")
            www.click("#settingsBtn")
            www.wait_for_timeout(500)
            www.fill("#icsUrl", ICS_URL)     # 다른 출처(구글 대신) — CORS 헤더 없음
            www.click("#icsSaveFetch")
            www.wait_for_function("() => !!window.NurungjiTest.icsState().lastError", timeout=20000)
            www.wait_for_timeout(300)
            wst = www.evaluate("() => window.NurungjiTest.icsState()")
            c.ok("iPad 웹에서는 보안상 직접 읽기가 막힐 수 있어, 폰/PC에서 불러온 일정이 GitHub 동기화로 함께 보입니다"
                 in wst["lastError"], "CORS 차단 시 안내 문구를 lastError 로 전한다", wst["lastError"][:80])
            wstate = www.locator("#icsUrlState").inner_text()
            c.ok("iPad 웹에서는 보안상 직접 읽기가 막힐 수 있어" in wstate, "상태 줄에 안내 문구가 보인다",
                 wstate[:100])
            www.screenshot(path=str(SHOT / "v171_ipad_web_cors.png"))
            c.ok(not www_err, "iPad 웹 화면 JS 오류 없음", str(www_err[:2]))
            www.close()
            web_host_browser.close()
            web_srv.shutdown()

            # ---------- G. 화면(스크린샷) + 가로 넘침 ----------
            print("\n· G. 화면 · 스크린샷")
            # 폰 360
            phone.set_viewport_size({"width": 360, "height": 800})
            phone.wait_for_timeout(300)
            phone.click("#settingsBtn")
            phone.wait_for_timeout(500)
            scroll_to_ics(phone, 0)
            over360 = overflow_of(phone)
            c.ok(not over360["over"], "360px 에서 .ics 카드가 가로로 넘치지 않는다", str(over360))
            phone.screenshot(path=str(SHOT / "v171_phone360_ics.png"))

            # 폰 390 — 안내 1·2·3 이 화면에 잘 나오게 (위 + 아래 두 장)
            phone.set_viewport_size({"width": 390, "height": 844})
            phone.wait_for_timeout(300)
            scroll_to_ics(phone, 0)
            over390 = overflow_of(phone)
            c.ok(not over390["over"], "390px 에서 .ics 카드가 가로로 넘치지 않는다", str(over390))
            phone.screenshot(path=str(SHOT / "v171_phone_ics.png"))
            scroll_to_ics(phone, 330)
            phone.screenshot(path=str(SHOT / "v171_phone_ics_b.png"))
            # 안내 3단계가 스크롤 안에 실제로 있다
            guides = phone.evaluate("""() => {
              const box = document.querySelector('#settingsModal .sheet-body').getBoundingClientRect();
              const items = [...document.querySelectorAll('#icsUrlHowto li')].map(li => li.innerText);
              const link = document.querySelector('#icsSettingsLink').innerText;
              const btn = document.querySelector('#icsSaveFetch').innerText;
              return { items, link, btn };
            }""")
            c.ok(len(guides["items"]) == 3 and "설정 페이지 열기" in guides["link"] and "저장 및 불러오기" in guides["btn"],
                 "안내 1·2·3 과 [설정 페이지 열기]·[저장 및 불러오기] 가 화면에 있다")

            # 아이패드 1024 · PC 1440 (같은 앱을 넓혀 찍는다)
            for name, vp in (("ipad", {"width": 1024, "height": 1366}), ("pc", {"width": 1440, "height": 900})):
                phone.set_viewport_size(vp)
                phone.wait_for_timeout(400)
                scroll_to_ics(phone, 0)
                ov = overflow_of(phone)
                c.ok(not ov["over"], "%s(%dpx) 에서 .ics 카드가 가로로 넘치지 않는다" % (name, vp["width"]), str(ov))
                phone.screenshot(path=str(SHOT / ("v171_%s_ics.png" % name)))
                if name == "pc":
                    scroll_to_ics(phone, 0)

            c.ok(not errs and not pc2_err, "PC 화면 JS 오류 없음", str((errs + pc2_err)[:3]))
            phone.close()
            pc2.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            ICS_SRV.shutdown()
        except Exception:
            pass

    return c.summary()


if __name__ == "__main__":
    sys.exit(main())
