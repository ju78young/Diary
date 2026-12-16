'use strict';
/* ============================================================
   누룽지 다이어리 · 폰 ↔ PC 동기화 (v1.3.0)

   구글 드라이브의 '누룽지 다이어리 동기화' 폴더 한 곳에
     · nurungji_diary_sync.json        — 하루·달·월별 메모 기록 (사진은 이름만)
     · nurungji_photo_<id>.jpg         — 사진 한 장씩 (새 사진만 올리고, 없는 사진만 받는다)
   를 두고 폰과 PC가 같은 내용을 보도록 맞춘다.

   · 자동: 앱을 열 때 · 기록을 고친 뒤 4초 · 창으로 돌아올 때 · 20초마다 조용히 확인
   · 수동: 백업 화면의 [지금 동기화]
   · 규칙: 같은 날짜·달 기록은 updatedAt 이 더 새로운 쪽이 남는다(마지막에 고친 쪽).
           지운 날짜는 '지움 표시'를 남겨 양쪽에서 함께 지운다.

   v1.7.0 — 동기화 방식을 두 가지로 고를 수 있다.
     · GitHub 비공개 저장소 (추천) — 개인 토큰(PAT) 하나로 계속 쓴다. 만료가 없다.
     · 구글 드라이브 — 지금까지 쓰던 방식. '테스트 중' 앱이라 7일마다 다시 승인해야 한다.
   그리고 구글 응답의 401(토큰 만료)과 403(권한·한도)을 갈라서 보여 준다 —
   예전에는 403 까지 '연결 만료'로 뭉뚱그려 토큰을 지워 버려서, 연결하자마자
   다시 만료로 돌아가는 것처럼 보였다.

   v1.5.0 — 기기가 세 가지가 되었다.
     · 폰(Android 앱)   : window.NurungjiBridge 로 네이티브가 구글 통신을 대신한다
     · PC(Windows)      : http://127.0.0.1 의 로컬 서버(/api/…)가 대신한다
     · 아이패드·웹(PWA) : 브라우저가 구글에 직접 묻는다. 승인은 구글 승인 화면으로
                          넘어갔다가(#access_token) 돌아오는 방식이고, 토큰은
                          localStorage 에 1시간짜리로 둔다 (클라이언트 보안 비밀 불필요).
   ============================================================ */
(function () {
  const VERSION = '1.7.1';
  const HAS_BRIDGE = !!window.NurungjiBridge;
  /* 웹(아이패드 Safari·브라우저)인지 — 안드로이드 브리지도, PC 로컬 서버도 없는 http(s) 페이지.
     PC 판은 늘 http://127.0.0.1 에서 열리므로 그 둘은 PC 로 본다 (v1.5.0) */
  const IS_WEB = !HAS_BRIDGE && /^https?:$/.test(location.protocol) &&
                 !/^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname);
  const IS_PC = !HAS_BRIDGE && !IS_WEB;
  const KEY = 'nurungji.sync.v1';
  /* 웹 승인 결과(액세스 토큰) — 앱 설정과 따로 둔다. 1시간이 지나면 스스로 만료된다 */
  const WEB_KEY = 'nurungji.sync.web.v1';
  const WEB_PENDING = 'nurungji.sync.web.pending';
  const SYNC_NAME = 'nurungji_diary_sync.json';
  const PHOTO_PREFIX = 'nurungji_photo_';
  const FOLDER_NAME = '누룽지 다이어리 동기화';
  const SCOPES = 'openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive.file';
  /* 웹은 앱이 만든 파일만(drive.file)이 기본이고, 기존 폰·PC 동기화 파일까지 함께 쓰려면
     '드라이브 전체 보기'(drive)를 고른다 — OAuth 클라이언트가 다르면 drive.file 로는
     다른 기기가 만든 파일이 보이지 않을 수 있기 때문 (v1.5.0) */
  const WEB_SCOPES = {
    file: 'openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive.file',
    full: 'openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive'
  };
  const SCOPE_SHORT = '드라이브 파일 · 이메일';
  const DEBOUNCE_MS = 4000;          // 수정 후 4초 조용하면 자동 업로드
  const FOCUS_GAP_MS = 15000;        // 창으로 돌아왔을 때 확인 간격
  const IDLE_POLL_MS = 20000;        // 주기적 확인

  /* ── GitHub 비공개 저장소 동기화 (v1.7.0) ──────────────────────────────
     구글 OAuth(데스크톱 클라이언트)는 동의 화면이 '테스트 중'이라 7일마다 토큰이 죽는다.
     사용자의 GitHub 개인 토큰(PAT)은 만료를 직접 정할 수 있어 한 번 넣으면 계속 쓴다.
     기록은 사용자 계정의 **비공개** 저장소에만 올라가고, 토큰은 이 기기(브라우저 저장소)에만
     둔다 — 공개 저장소·공개 릴리즈·동기화 파일 어디에도 토큰을 넣지 않는다. */
  const GH_API = 'https://api.github.com';
  const GH_SYNC_PATH = 'nurungji_diary_sync.json';
  const GH_PHOTO_DIR = 'photos';
  const GH_TOKEN_URL = 'https://github.com/settings/tokens/new?scopes=repo&description=NurungjiDiary';
  const GH_BATCH_FILES = 8;                  // 한 커밋에 담는 사진 수
  const GH_BATCH_BYTES = 12 * 1024 * 1024;   // 한 커밋에 담는 사진 용량
  const API = 'https://www.googleapis.com';
  const UPLOAD = 'https://www.googleapis.com/upload/drive/v3/files';

  /* 빌드할 때 실제 클라이언트 ID 로 바뀐다 (PC 는 서버 config.json 값을 쓴다) */
  let BAKED = { clientId: '', clientSecret: '' };
  if (/^__NURUNGJI/.test(BAKED.clientId)) BAKED = { clientId: '', clientSecret: '' };
  /* 웹에서는 이 안에 박힌 데스크톱 앱 클라이언트를 쓰지 않는다 — 웹은 '웹 애플리케이션'
     클라이언트만 승인 화면을 열 수 있다.
     v1.5.3 — 웹 기본값(WEB_FALLBACK_ID)에 사용자의 '웹 애플리케이션' 클라이언트 ID 를 넣었다.
     보안 비밀(GOCSPX-…)이 없는 공개 웹 클라이언트라 저장소에 두어도 되고, 이렇게 하면
     아이패드 Safari·홈 화면에 추가한 앱 어느 쪽을 열어도 ID 를 붙여넣지 않고 바로
     [연결 (구글 승인)] 을 누를 수 있다. 설정에 다른 ID 를 넣으면 그 값이 먼저 쓰인다. */
  const WEB_FALLBACK_ID = '334647469588-vfe043fg5fpkh6knao2g0sofndepam5b.apps.googleusercontent.com';

  const $ = s => document.querySelector(s);
  const $$ = s => Array.prototype.slice.call(document.querySelectorAll(s));
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const nowIso = () => new Date().toISOString();
  const fmtTime = ms => ms ? new Date(ms).toLocaleString('ko-KR') : '—';
  function readJSON(s) { try { return JSON.parse(s); } catch (e) { return null; } }
  /** 앱의 알림줄(#toast)을 그대로 쓴다 — 앱 안의 toast() 는 app.js 안에만 있어서 따로 둔다 */
  let toastTimer = 0;
  function toast(msg, ms) {
    const el = document.getElementById('toast');
    if (!el) { console.log('[누룽지]', msg); return; }
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), ms || 2400);
  }

  /* ---------------- 이 기기의 동기화 설정 ---------------- */
  const settings = Object.assign({
    auto: true,                 // 자동 동기화
    email: '',                  // 연결된 구글 계정
    lastSyncAt: 0,              // 마지막으로 양쪽을 맞춘 시각
    remoteModified: '',         // 드라이브 동기화 파일의 modifiedTime
    deviceId: '', deviceName: IS_WEB ? '아이패드' : (IS_PC ? '노트북' : '폰'),
    clientId: '', clientSecret: '',
    webScope: 'file',           // 웹에서 쓸 구글 권한 (file = drive.file / full = drive)
    folderGate: false,          // 웹: 기존 동기화 폴더를 못 찾아 '드라이브 전체 보기' 안내를 띄울 때 (v1.5.4)
    folderId: '',
    tombstones: { days: {}, months: {}, memos: {} },
    known: { days: [], months: [], memos: [] },
    lastError: '',
    needsReconnect: false,      // 토큰이 죽어 다시 승인이 필요하다 (v1.5.9)
    lastErrorDetail: '',        // 구글 응답의 실제 오류 문구 (진단용)
    /* v1.7.0 — 동기화 방식과 그 상태
       provider: 'github' = 비공개 저장소(추천·만료 없음) / 'drive' = 구글 드라이브(7일 재연결) */
    provider: 'github',
    ghToken: '',                // 개인 토큰(PAT) — 이 기기 브라우저 저장소에만 둔다
    ghLogin: '',                // 토큰 주인의 GitHub 아이디
    ghRepo: '',                 // '소유자/저장소명'
    ghBranch: 'main',
    ghHead: '',                 // 마지막으로 맞춘 커밋 sha — 바뀌었는지 가볍게 확인하는 데 쓴다
    ghNeedsConnect: false,      // 토큰이 거부되어 다시 넣어야 한다
    ghLastSyncAt: 0,
    blockedUntil: 0,            // 403·429(권한·한도) 뒤 잠시 자동 동기화를 멈춘다 (v1.7.0)
    lastErrorKind: ''           // 'auth' | 'blocked' | 'config' | 'network' | ''
  }, readJSON(localStorage.getItem(KEY)) || {});
  if (!settings.deviceId) settings.deviceId = 'd' + Math.random().toString(36).slice(2, 10);
  if (IS_PC) { settings.deviceName = settings.deviceName || '노트북'; }
  if (IS_WEB) {
    const ua = navigator.userAgent || '';
    const guess = /iPad/.test(ua) || (/Macintosh/.test(ua) && (navigator.maxTouchPoints || 0) > 1) ? '아이패드'
      : /iPhone/.test(ua) ? '아이폰'
        : /Android/.test(ua) ? '갤럭시 탭' : '웹 브라우저';
    if (!settings.deviceName || settings.deviceName === '폰') settings.deviceName = guess;
  }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(settings)); } catch (e) { /* 용량 초과 등 */ } }
  /* 빌드에 박혀 있는 클라이언트(ID·보안 비밀)를 이 기기 설정에도 한 번 적어 둔다 (v1.5.9)
     — 앱을 새 판으로 덮어 설치할 때 공개 빌드(박은 값 없음)로 바뀌어도,
       localStorage 의 이 값이 남아 폰 동기화가 끊기지 않는다.
     — 폰(안드로이드 브리지)에서만 한다. PC 는 config.json(서버)이 클라이언트 값을 갖고 있어
       여기서 설정을 건드리면 오히려 서버 값을 덮을 수 있다. */
  if (HAS_BRIDGE && !IS_WEB && BAKED.clientId && !settings.clientId) {
    settings.clientId = BAKED.clientId;
    settings.clientSecret = BAKED.clientSecret || '';
    save();
  }

  /* ---------------- 웹 승인 토큰 (아이패드·브라우저) ---------------- */
  let WEB = Object.assign({ token: '', expiresAt: 0, email: '', scope: '', at: 0 },
    readJSON(localStorage.getItem(WEB_KEY)) || {});
  function webSave() { try { localStorage.setItem(WEB_KEY, JSON.stringify(WEB)); } catch (e) { /* 무시 */ } }
  /** 아직 시간이 남은 토큰만 돌려준다 (1시간짜리 — 만료되면 빈 문자열) */
  function webToken() {
    if (!WEB.token) return '';
    if (Date.now() >= Number(WEB.expiresAt || 0)) return '';
    return WEB.token;
  }
  /** 승인 화면에서 돌아올 주소 — 구글 콘솔에 '승인된 리디렉션 URI'로 똑같이 넣어야 한다 */
  function webRedirectUri() {
    return location.origin + location.pathname.replace(/index\.html$/i, '');
  }

  function cfg() {
    if (IS_WEB) return { clientId: settings.clientId || WEB_FALLBACK_ID || '', clientSecret: '' };
    return {
      clientId: settings.clientId || BAKED.clientId || '',
      clientSecret: settings.clientSecret || BAKED.clientSecret || ''
    };
  }
  function webScopes() { return WEB_SCOPES[settings.webScope === 'full' ? 'full' : 'file']; }

  /* ---------------- IndexedDB (앱과 같은 저장소) ----------------
     앱(app.js)은 'nurungji-diary' DB 에 days·months·memos·photos·meta 를 쓴다.
     동기화는 그 저장소를 그대로 읽고 쓴다 — 버전은 앱이 만든 것을 그대로 연다. */
  function idb() {
    return new Promise((res, rej) => {
      const r = indexedDB.open('nurungji-diary');
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error || new Error('IndexedDB 오류'));
    });
  }
  async function storeAll(name) {
    const db = await idb();
    try {
      if (!db.objectStoreNames.contains(name)) throw new Error('저장소 준비 중');
      return await new Promise((res, rej) => {
        const q = db.transaction(name, 'readonly').objectStore(name).getAll();
        q.onsuccess = () => res(q.result || []);
        q.onerror = () => rej(q.error);
      });
    } finally { db.close(); }
  }
  async function storeGet(name, key) {
    const db = await idb();
    try {
      return await new Promise((res, rej) => {
        const q = db.transaction(name, 'readonly').objectStore(name).get(key);
        q.onsuccess = () => res(q.result || null);
        q.onerror = () => rej(q.error);
      });
    } finally { db.close(); }
  }
  async function storePut(name, value) {
    const db = await idb();
    try {
      return await new Promise((res, rej) => {
        const t = db.transaction(name, 'readwrite');
        t.objectStore(name).put(value);
        t.oncomplete = () => res(true);
        t.onerror = () => rej(t.error);
      });
    } finally { db.close(); }
  }
  async function storeDel(name, key) {
    const db = await idb();
    try {
      return await new Promise((res, rej) => {
        const t = db.transaction(name, 'readwrite');
        t.objectStore(name).delete(key);
        t.oncomplete = () => res(true);
        t.onerror = () => rej(t.error);
      });
    } finally { db.close(); }
  }
  async function storeDelMany(name, keys) {
    if (!keys.length) return;
    const db = await idb();
    try {
      return await new Promise((res, rej) => {
        const t = db.transaction(name, 'readwrite');
        keys.forEach(k => t.objectStore(name).delete(k));
        t.oncomplete = () => res(true);
        t.onerror = () => rej(t.error);
      });
    } finally { db.close(); }
  }

  /* ---------------- 사진 ↔ dataURL ---------------- */
  function blobToDataUrl(blob) {
    return new Promise((res, rej) => {
      const fr = new FileReader();
      fr.onload = () => res(fr.result);
      fr.onerror = () => rej(fr.error);
      fr.readAsDataURL(blob);
    });
  }
  function b64ToBytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function bytesToB64(bytes) {
    let s = '';
    const CH = 0x8000;
    for (let i = 0; i < bytes.length; i += CH) s += String.fromCharCode.apply(null, bytes.subarray(i, i + CH));
    return btoa(s);
  }
  function dataUrlToBlob(u) {
    const [head, b64] = String(u).split(',');
    const mime = (head.match(/:(.*?);/) || [])[1] || 'image/jpeg';
    return new Blob([b64ToBytes(b64)], { type: mime });
  }
  async function makeThumb(blob) {
    try {
      const url = URL.createObjectURL(blob);
      const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
      const c = document.createElement('canvas');
      const sw = img.naturalWidth || 1, sh = img.naturalHeight || 1;
      const r = Math.min(1, 240 / Math.max(sw, sh));
      c.width = Math.max(1, Math.round(sw * r)); c.height = Math.max(1, Math.round(sh * r));
      const g = c.getContext('2d');
      g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
      g.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      const out = await new Promise(res2 => c.toBlob(res2, 'image/jpeg', 0.7));
      return out || blob;
    } catch (e) { return blob; }
  }

  /* ---------------- 기기 안 기록 → 동기화 기록 모양 ---------------- */
  function acctRecord(a) {
    const acc = a || {};
    return {
      amount: acc.amount || '', profit: acc.profit || '', pension: acc.pension || '', isa: acc.isa || '',
      amountAuto: !!acc.amountAuto, amountManual: !!acc.amountManual,
      note: acc.note || '', index: acc.index || null,
      photos: (acc.photos || []).map(p => ({ id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0 }))
    };
  }
  function photoMeta(p) {
    const row = { id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0 };
    if (p.layout) row.layout = p.layout;
    return row;
  }
  function dayRecord(d) {
    return {
      date: d.date, weather: d.weather || null, temp: d.temp || '', shift: d.shift || null, mood: d.mood || '',
      memo: d.memo || '',
      schedules: (d.schedules || []).map(s => ({ id: s.id, time: s.time || '', title: s.title || '', done: !!s.done, src: s.src })),
      photos: (d.photos || []).map(photoMeta),
      evCharge: d.evCharge || '',
      meals: Object.assign({ breakfast: '', lunch: '', dinner: '', snack: '' }, d.meals || {}),
      meds: Object.assign({ done: false, time: '', note: '', morning: false, lunch: false, evening: false }, d.meds || {}),
      shopping: d.shopping || [],
      account: acctRecord(d.account),
      weekMemo: weekMemoRecord(d.weekMemo),
      draw: drawRecord(d.draw),                 // ✍️ 손글씨 (v1.5.7)
      journal: journalRecord(d.journal),        // 📔 일일일지 (v1.5.9)
      updatedAt: d.updatedAt || 0
    };
  }
  /** 📔 일일일지 — 시간·제목·내용 (빈 항목은 버린다) */
  function journalRecord(list) {
    if (!Array.isArray(list)) return [];
    const out = [];
    for (const it of list) {
      if (!it || typeof it !== 'object') continue;
      const time = String(it.time || '').slice(0, 5);
      const title = String(it.title || '').slice(0, 120);
      const text = String(it.text || '').slice(0, 4000);
      if (!title && !text) continue;
      out.push({ id: it.id || '', time: /^\d{2}:\d{2}$/.test(time) ? time : '', title: title, text: text, at: Number(it.at) || 0 });
    }
    return out;
  }
  /* ✍️ 손글씨 (v1.5.7) — 벡터 획을 그대로 싣는다.
     좌표는 칸 대비 0~1, 굵기는 칸 폭 %, 압력 0~1 이라 기기·화면·PDF 칸이 달라도 같은 자리에 찍힌다.
     좌표를 소수 넷째 자리로 줄여 JSON 을 가볍게 한다(칸 폭 200px 에서 0.02px 차이). */
  function drawRecord(draw) {
    if (!draw || typeof draw !== 'object' || !Array.isArray(draw.strokes)) return null;
    const strokes = [];
    for (const s of draw.strokes) {
      if (!s || !Array.isArray(s.p) || s.p.length < 6) continue;
      const p = [];
      for (const v of s.p) { const n = Number(v); if (Number.isFinite(n)) p.push(Math.round(n * 10000) / 10000); }
      if (p.length < 6) continue;
      strokes.push({
        m: (s.m === 'hi' || s.m === 'er') ? s.m : 'pen',
        c: String(s.c || '#1F1B16').slice(0, 9),
        s: Number(s.s) || 1,
        p: p
      });
    }
    if (!strokes.length) return null;
    const ar = Number(draw.ar);
    return { v: 1, ar: (ar > 0.1 && ar < 10) ? ar : 0.68, strokes: strokes, ts: Number(draw.ts) || 0 };
  }
  /** 주간 종이 MEMO 칸 (v1.4.0) — 그 주 일요일 기록에 담긴 글·사진 */
  function weekMemoRecord(wm) {
    if (!wm || typeof wm !== 'object') return null;
    const photos = (wm.photos || []).map(photoMeta);
    const note = String(wm.note || '');
    const draw = drawRecord(wm.draw);
    if (!note && !photos.length && !draw) return null;
    return { note: note, photos: photos, draw: draw };
  }
  function monthRecord(m) {
    return {
      month: m.month,
      items: (m.items || []).map(it => ({
        id: it.id, key: it.key || '', title: it.title || '', custom: !!it.custom,
        amount: it.amount || '', memo: it.memo || '',
        photos: (it.photos || []).map(photoMeta)
      })),
      updatedAt: m.updatedAt || 0
    };
  }
  function memoRecord(m) {
    return {
      month: m.month,
      note: m.note || '',
      items: (m.items || []).map(it => {
        const row = { id: it.id, type: it.type, x: it.x, y: it.y, w: it.w, h: it.h, z: it.z || 1 };
        if (it.type === 'note') row.text = it.text || '';
        else { row.ar = it.ar || 0.75; row.photoId = it.photoId; }
        return row;
      }),
      updatedAt: m.updatedAt || 0
    };
  }

  /** 📋 일간 항목 설정 — 앱(app.js)과 주고받는다 (v1.5.9) */
  function localPrefsOf() {
    const api = window.NurungjiDiary;
    if (api && typeof api.prefs === 'function') {
      try {
        const p = api.prefs();
        if (p && p.dayFields) return p;
      } catch (e) { /* 무시 */ }
    }
    return { dayFields: {}, updatedAt: 0 };
  }
  function applyPrefsToApp(prefs) {
    const api = window.NurungjiDiary;
    if (!api || typeof api.applyPrefs !== 'function') return false;
    try { return !!api.applyPrefs(prefs); } catch (e) { return false; }
  }

  async function buildLocal() {
    const [days, months, memos] = await Promise.all([storeAll('days'), storeAll('months'), storeAll('memos')]);
    return {
      days: days.filter(d => d && d.date).map(dayRecord),
      months: months.filter(m => m && m.month).map(monthRecord),
      memos: memos.filter(m => m && m.month).map(memoRecord)
    };
  }
  /** 동기화 기록에서 사진 id 만 모은다 (사진은 따로 올리고 받는다) */
  function photoIdsOf(recs) {
    const ids = new Set();
    (recs.days || []).forEach(d => {
      (d.photos || []).forEach(p => p && p.id && ids.add(p.id));
      ((d.account && d.account.photos) || []).forEach(p => p && p.id && ids.add(p.id));
      ((d.weekMemo && d.weekMemo.photos) || []).forEach(p => p && p.id && ids.add(p.id));
    });
    (recs.months || []).forEach(m => (m.items || []).forEach(it => (it.photos || []).forEach(p => p && p.id && ids.add(p.id))));
    (recs.memos || []).forEach(m => (m.items || []).forEach(it => { if (it && it.photoId) ids.add(it.photoId); }));
    return ids;
  }

  /* ---------------- 구글 통신 (PC: 로컬 서버 경유 / 폰: 네이티브 브리지) ---------------- */
  const waits = new Map();
  let seq = 0;
  function wrapBridge() {
    if (IS_PC) return;
    const net = window.NurungjiNet || (window.NurungjiNet = {});
    const prevResult = net.onResult, prevDown = net.onDownloaded;
    net.onResult = function (id, status, body) {
      const p = waits.get(id);
      if (p && p.kind === 'http') {
        waits.delete(id);
        const st = Number(status);
        if (st < 0) p.reject(new Error(body || '네트워크 오류'));
        else p.resolve({ status: st, body: body || '' });
        return;
      }
      return prevResult && prevResult.apply(net, arguments);
    };
    net.onDownloaded = function (id, status, size) {
      const p = waits.get(id);
      if (p && p.kind === 'download') {
        waits.delete(id);
        if (Number(status) < 0) p.reject(new Error('다운로드 실패'));
        else p.resolve({ status: Number(status), size: Number(size) });
        return;
      }
      return prevDown && prevDown.apply(net, arguments);
    };
    const oauth = window.NurungjiOAuth || (window.NurungjiOAuth = {});
    const prevOAuth = oauth.onResult;
    oauth.onResult = function (json) {
      const d = typeof json === 'string' ? readJSON(json) : json;
      const p = d && waits.get(d.id);
      if (p && p.kind === 'oauth') {
        waits.delete(d.id);
        if (d.ok) p.resolve(d);
        else p.reject(new Error(d.error || '연결이 취소되었습니다'));
        return;
      }
      return prevOAuth && prevOAuth.apply(oauth, arguments);
    };
  }
  function bridgeWait(kind, ms) {
    const id = 'sync' + (++seq);
    let timer = 0;
    const p = new Promise((resolve, reject) => {
      waits.set(id, {
        kind,
        resolve: v => { clearTimeout(timer); resolve(v); },
        reject: e => { clearTimeout(timer); reject(e); }
      });
      // 응답이 끝내 오지 않으면 그대로 두지 않고 실패로 끝낸다 (v1.3.8)
      // — 예전에는 Map 에서만 지워서 await 가 영원히 걸려 '동기화 중…' 에 머물렀다.
      timer = setTimeout(() => {
        if (waits.has(id)) {
          waits.delete(id);
          reject(new Error(kind === 'oauth' ? '구글 승인 응답이 없습니다 — 잠시 뒤 다시 연결해 주세요'
                                             : '구글 응답이 없습니다 (시간 초과)'));
        }
      }, ms || 120000);
    });
    return { id, p };
  }

  /** PC 로컬 서버 호출 — 응답이 없으면 기다리지 않고 실패로 끝낸다 (v1.3.8) */
  async function pcFetch(url, opts, ms) {
    opts = opts || {};
    if (typeof AbortController === 'undefined') return fetch(url, opts);
    const ac = new AbortController();
    const timer = setTimeout(() => { try { ac.abort(); } catch (e) { /* 무시 */ } }, ms || 30000);
    try {
      return await fetch(url, Object.assign({}, opts, { signal: ac.signal }));
    } catch (e) {
      if (e && (e.name === 'AbortError' || /abort/i.test(String(e.message || '')))) {
        throw new Error('PC 서버 응답이 없습니다 (시간 초과)');
      }
      throw e;
    } finally { clearTimeout(timer); }
  }

  /* ───────────── 웹(아이패드) — 브라우저가 구글에 직접 묻는다 (v1.5.0) ─────────────
     · Authorization: Bearer <토큰> 만 붙이고 그대로 fetch 한다 (구글 API 는 CORS 를 허용)
     · 401 이 오면 토큰을 지우고 '다시 승인' 안내를 띄운다 — 자동 동기화는 스스로 멈춘다
     · 클라이언트 보안 비밀은 쓰지 않는다 */
  let webAuthNotedAt = 0;
  function webAuthExpired() {
    WEB = { token: '', expiresAt: 0, email: WEB.email || '', scope: '', at: WEB.at || 0 };
    webSave();
    settings.lastError = '구글 승인이 만료되었습니다 (1시간) — [연결]을 눌러 다시 승인해 주세요';
    save();
    try { paint(); } catch (e) { /* 카드가 아직 없을 수 있다 */ }
    if (Date.now() - webAuthNotedAt > 4000) {
      webAuthNotedAt = Date.now();
      toast('구글 승인이 만료되었습니다 · 설정에서 [연결]을 다시 눌러 주세요', 5200);
    }
  }
  async function webRequest(method, url, opts) {
    opts = opts || {};
    const token = webToken();
    if (!token) { webAuthExpired(); throw new Error('구글 승인이 만료되었습니다 — [연결]을 눌러 다시 승인해 주세요'); }
    const headers = Object.assign({}, opts.headers || {});
    headers['Authorization'] = 'Bearer ' + token;
    let res;
    try {
      res = await fetch(url, { method, headers, body: opts.body });
    } catch (e) {
      throw new Error('구글에 연결하지 못했습니다 — 인터넷 연결을 확인해 주세요');
    }
    if (res.status === 401) { webAuthExpired(); }
    const body = await res.text();
    return { status: res.status, body };
  }
  /** 웹에서 이진 파일 받기 → base64 */
  async function webDownloadB64(url) {
    const token = webToken();
    if (!token) { webAuthExpired(); throw new Error('구글 승인이 만료되었습니다 — [연결]을 눌러 다시 승인해 주세요'); }
    let res;
    try { res = await fetch(url, { headers: { 'Authorization': 'Bearer ' + token } }); }
    catch (e) { throw new Error('사진을 받지 못했습니다 — 인터넷 연결을 확인해 주세요'); }
    if (res.status === 401) webAuthExpired();
    if (res.status !== 200) throw new Error('사진을 받지 못했습니다 HTTP ' + res.status);
    const buf = new Uint8Array(await res.arrayBuffer());
    return bytesToB64(buf);
  }

  async function http(method, url, opts) {
    opts = opts || {};
    if (IS_WEB) return await webRequest(method, url, opts);
    if (IS_PC) {
      const res = await pcFetch('/api/google', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method, url, headers: opts.headers || {}, body: opts.body || '' })
      }, opts.timeout || 45000);
      if (!res.ok) {
        const t = await res.text();
        throw new Error('로컬 서버 오류 HTTP ' + res.status + ' ' + t.slice(0, 120));
      }
      const j = await res.json();
      if (j.error && !j.status) throw new Error(j.error);
      return { status: Number(j.status) || 0, body: j.body || '' };
    }
    const w = bridgeWait('http');
    window.NurungjiBridge.http(w.id, opts.clientId || syncClientId(), method, url, JSON.stringify(opts.headers || {}), opts.body || '');
    return await w.p;
  }

  /** 이진 파일 받기 → base64 문자열 */
  async function httpBinaryB64(url) {
    if (IS_WEB) return await webDownloadB64(url);
    if (IS_PC) {
      const res = await pcFetch('/api/google', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method: 'GET', url, asBase64: true })
      }, 120000);
      const j = await res.json();
      if (!res.ok) throw new Error('로컬 서버 오류 HTTP ' + res.status);
      if (j.status !== 200 || !j.base64) throw new Error('사진을 받지 못했습니다 HTTP ' + j.status);
      return j.base64;
    }
    const w = bridgeWait('download');
    window.NurungjiBridge.download(w.id, syncClientId(), url, '{}');
    const info = await w.p;
    if (info.status !== 200) throw new Error('사진을 받지 못했습니다 HTTP ' + info.status);
    const parts = [];
    let off = 0;
    while (off < info.size) {
      const b64 = window.NurungjiBridge.cacheRead(w.id, off, 240000);
      if (!b64) break;
      const bytes = b64ToBytes(b64);
      parts.push(bytes);
      off += bytes.length;
    }
    window.NurungjiBridge.cacheClear(w.id);
    const all = new Uint8Array(parts.reduce((n, b) => n + b.length, 0));
    let o = 0;
    for (const b of parts) { all.set(b, o); o += b.length; }
    return bytesToB64(all);
  }

  /** 파일 올리기 (multipart). bytes 는 Uint8Array 또는 문자열
      v1.3.8 — 드라이브 API v3 에서 기존 파일을 덮어쓸 때는 PATCH(files.update) 여야 한다.
      POST 는 새 파일(files.create)만 되므로, 예전에는 첫 생성 뒤의 갱신이 모두 실패했다.
      또 PATCH 의 메타데이터에는 parents 를 넣으면 400/403 이 나서 이름 같은 허용 필드만 보낸다. */
  async function uploadFile(opts) {
    const boundary = 'nurungji' + Date.now().toString(36);
    const meta = { name: opts.name, mimeType: opts.mime || 'application/octet-stream' };
    if (opts.parentId && !opts.fileId) meta.parents = [opts.parentId];
    const method = opts.fileId ? 'PATCH' : 'POST';
    const head = `--${boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(meta)}\r\n--${boundary}\r\nContent-Type: ${meta.mimeType}\r\n\r\n`;
    const tail = `\r\n--${boundary}--`;
    const headBytes = new TextEncoder().encode(head);
    const tailBytes = new TextEncoder().encode(tail);
    const body = (opts.text !== undefined) ? opts.text : opts.bytes;
    const bodyBytes = (typeof body === 'string') ? new TextEncoder().encode(body) : body;
    const url = opts.fileId
      ? `${UPLOAD}/${opts.fileId}?uploadType=multipart&fields=id,name,modifiedTime,size`
      : `${UPLOAD}?uploadType=multipart&fields=id,name,modifiedTime,size`;
    const headers = { 'Content-Type': 'multipart/related; boundary=' + boundary };

    if (IS_PC) {
      const all = new Uint8Array(headBytes.length + bodyBytes.length + tailBytes.length);
      all.set(headBytes, 0); all.set(bodyBytes, headBytes.length); all.set(tailBytes, headBytes.length + bodyBytes.length);
      const res = await pcFetch('/api/upload', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method, url, headers, dataB64: bytesToB64(all) })
      }, 180000);
      const j = await res.json();
      return { status: Number(j.status) || 0, body: j.body || '' };
    }
    const all = new Uint8Array(headBytes.length + bodyBytes.length + tailBytes.length);
    all.set(headBytes, 0); all.set(bodyBytes, headBytes.length); all.set(tailBytes, headBytes.length + bodyBytes.length);
    if (IS_WEB) {
      const token = webToken();
      if (!token) { webAuthExpired(); throw new Error('구글 승인이 만료되었습니다 — [연결]을 눌러 다시 승인해 주세요'); }
      let res;
      try {
        res = await fetch(url, { method, headers: Object.assign({ 'Authorization': 'Bearer ' + token }, headers), body: all });
      } catch (e) { throw new Error('올리지 못했습니다 — 인터넷 연결을 확인해 주세요'); }
      if (res.status === 401) webAuthExpired();
      return { status: res.status, body: await res.text() };
    }
    const w = bridgeWait('http', 180000);
    window.NurungjiBridge.uploadBegin(w.id, syncClientId(), method, url, JSON.stringify(headers));
    const CHUNK = 280000;
    for (let off = 0; off < all.length; off += CHUNK) {
      if (!window.NurungjiBridge.uploadChunk(w.id, bytesToB64(all.subarray(off, off + CHUNK)))) throw new Error('업로드 준비 실패');
    }
    window.NurungjiBridge.uploadEnd(w.id);
    return await w.p;
  }

  function syncClientId() {
    return settings.clientId || BAKED.clientId || 'sync';
  }
  /* ---------------- 구글 응답 해석 (v1.7.0) ----------------
     401 = 토큰이 죽었다(다시 연결). 403·429 = 권한·한도 문제(토큰은 살아 있다).
     예전 `needsReconnect()` 는 403 도 '만료'로 보고 토큰을 지워 버렸다. 그래서
     연결에 성공한 직후의 동기화가 403 을 만나면 곧바로 '연결 만료'가 떠서
     “연결되었다는데 계속 만료”로 보였다. 이제 둘을 갈라 다룬다. */
  function errInfo(status, body) {
    const j = readJSON(body) || {};
    const e = j.error;
    let code = '', msg = '', reason = '';
    if (typeof e === 'string') { code = e; msg = String(j.error_description || ''); }
    else if (e && typeof e === 'object') {
      code = String(e.status || e.code || '');
      msg = String(e.message || j.error_description || '');
      const list = Array.isArray(e.errors) ? e.errors : [];
      const first = list.find(x => x && (x.reason || x.message)) || null;
      reason = String((first && (first.reason || first.message)) || e.reason || '');
    }
    if (!code && typeof j.message === 'string') msg = msg || j.message;
    if (!code && typeof j.status === 'string') code = j.status;
    return { status: Number(status) || 0, code: code, msg: msg, reason: reason, raw: String(body || '') };
  }
  /** 토큰이 죽었는가 — 401 이거나 본문에 invalid_grant/invalid_token 류가 있을 때만 (v1.7.0) */
  function isAuthExpired(status, body) {
    if (Number(status) === 401) return true;
    const i = errInfo(status, body);
    const all = (i.code + ' ' + i.msg + ' ' + i.reason).toLowerCase();
    if (Number(status) === 403) return /invalid_grant|invalid_token|unauthorized_client|token_expired|login required/.test(all);
    return /invalid_grant|invalid_token|unauthorized_client|token_expired/.test(all);
  }
  /** 옛 이름 — 다른 곳에서 부르던 자리 호환 */
  function needsReconnect(status, body) { return isAuthExpired(status, body); }
  /** 구글이 준 실제 오류 문구 — 화면에 그대로 보여 줘야 원인을 알 수 있다 (v1.5.9·v1.7.0) */
  function googleErrText(status, body) {
    const i = errInfo(status, body);
    const bits = [];
    if (i.code) bits.push(i.code);
    if (i.msg) bits.push(i.msg);
    if (i.reason && i.reason !== i.msg) bits.push(i.reason);
    let tail = bits.join(' · ');
    if (!tail) tail = String(body || '').replace(/\s+/g, ' ').slice(0, 90);
    return ('HTTP ' + status + (tail ? ' · ' + tail : '')).slice(0, 190);
  }
  /** 403·429 를 사람이 읽을 수 있는 이유로 바꾼다 — 원인을 숨기지 않는다 (v1.7.0) */
  function explainGoogle(status, info) {
    const i = info || {};
    const all = ((i.code || '') + ' ' + (i.msg || '') + ' ' + (i.reason || '')).toLowerCase();
    if (/storagequotaexceeded|quota exceeded|storage quota/.test(all))
      return '구글 드라이브 저장공간이 가득 찼습니다 — 사진 몇 장을 지우거나 저장공간을 늘려 주세요';
    if (/insufficientfilepermissions|insufficientpermissions|appnotauthorizedtofile|permission_denied|forbidden/.test(all))
      return '이 앱에 드라이브 파일 권한이 없습니다 — [다시 연결]로 권한을 다시 승인해 주세요';
    if (/accessnotconfigured|service_disabled|api has not been used|not enabled/.test(all))
      return 'Google Cloud 에서 Drive API 사용 설정이 꺼져 있습니다 — 콘솔에서 켜 주세요';
    if (/ratelimitexceeded|userratelimitexceeded|dailylimitexceeded|too many requests/.test(all))
      return '구글 요청 한도에 걸렸습니다 — 잠시 뒤 자동으로 다시 시도합니다';
    if (Number(status) === 429) return '구글 요청이 너무 잦습니다 — 잠시 뒤 자동으로 다시 시도합니다';
    if (Number(status) === 403) return '구글이 이 요청을 거부했습니다(권한·한도)';
    if (Number(status) === 404) return '드라이브에서 동기화 파일을 찾지 못했습니다';
    return '구글 오류';
  }
  /** 한도·권한(403·429)으로 막혔을 때 — 토큰은 살려 두고 잠시 쉰다 (v1.7.0) */
  let blockedNotedAt = 0;
  function noteBlocked(status, info, text) {
    const all = ((info && ((info.code || '') + ' ' + (info.msg || '') + ' ' + (info.reason || ''))) || '').toLowerCase();
    const waitMs = /quota|limit/.test(all) || Number(status) === 429 ? 5 * 60 * 1000 : 60 * 1000;
    settings.blockedUntil = Date.now() + waitMs;
    settings.needsReconnect = false;          // 토큰은 멀쩡하다
    settings.lastErrorKind = 'blocked';
    settings.lastErrorDetail = text || '';
    settings.lastError = explainGoogle(status, info) + (text ? ' (' + text + ')' : '');
    save();
    try { paint(); } catch (e) { /* 카드가 아직 없을 수 있다 */ }
    if (Date.now() - blockedNotedAt > 8000) {
      blockedNotedAt = Date.now();
      toast(explainGoogle(status, info), 5200);
    }
  }
  /** 실패한 구글 요청을 상태에 반영하고 던질 오류를 만든다 (v1.7.0) */
  function httpFailed(status, body, what) {
    const info = errInfo(status, body);
    const text = googleErrText(status, body);
    if (isAuthExpired(status, body)) {
      authExpired(text);
      return new Error('구글 연결이 만료되었습니다 — [다시 연결]을 눌러 주세요 (' + text + ')');
    }
    if (Number(status) === 403 || Number(status) === 429) {
      noteBlocked(status, info, text);
      return new Error(explainGoogle(status, info) + ' (' + text + ')');
    }
    return new Error((what || '구글 드라이브') + ' 오류 · ' + text);
  }
  /* 토큰이 죽었을 때 (v1.5.9) — 죽은 토큰을 지우고 '다시 연결' 상태로 만든다.
     예전에는 isConnected() 가 계속 true 라서 20초마다 같은 실패를 반복하고,
     사용자는 왜 실패하는지도 모른 진 “동기화 실패”만 보았다. */
  let reconnectNotedAt = 0;
  function authExpired(detail) {
    try {
      if (!IS_WEB && !IS_PC && window.NurungjiBridge && window.NurungjiBridge.googleDisconnect) {
        window.NurungjiBridge.googleDisconnect(syncClientId());
      }
    } catch (e) { /* 무시 */ }
    if (IS_WEB) { WEB = { token: '', expiresAt: 0, email: WEB.email || '', scope: '', at: WEB.at || 0 }; webSave(); }
    if (IS_PC) window.__syncConnected = false;
    settings.needsReconnect = true;
    settings.lastErrorKind = 'auth';
    settings.lastErrorDetail = String(detail || '');
    settings.lastError = '구글 연결이 만료되었습니다 — [다시 연결]을 눌러 한 번만 승인해 주세요' +
      (detail ? ' (' + detail + ')' : '');
    save();
    try { paint(); } catch (e) { /* 카드가 아직 없을 수 있다 */ }
    if (Date.now() - reconnectNotedAt > 6000) {
      reconnectNotedAt = Date.now();
      toast('구글 연결이 만료되었습니다 · 위의 [다시 연결]을 눌러 주세요', 5600);
    }
  }
  /** 폰(안드로이드)이 마지막에 겪은 구글 오류 — 네이티브가 알려 준다 (v1.7.0) */
  function googlePhoneError() {
    try {
      const b = window.NurungjiBridge;
      if (!IS_WEB && !IS_PC && b && typeof b.googleLastError === 'function') {
        return String(b.googleLastError(syncClientId()) || '');
      }
    } catch (e) { /* 무시 */ }
    return '';
  }
  function clearReconnect() {
    settings.needsReconnect = false;
    settings.ghNeedsConnect = false;
    settings.lastErrorDetail = '';
    settings.lastError = '';
    settings.lastErrorKind = '';
    settings.blockedUntil = 0;
  }

  /* ---------------- 드라이브 ---------------- */
  const drive = {
    async q(query) {
      const url = `${API}/drive/v3/files?q=${encodeURIComponent(query)}&fields=files(id,name,modifiedTime,size,mimeType)&pageSize=1000&orderBy=modifiedTime desc`;
      const r = await http('GET', url);
      if (r.status !== 200) throw httpFailed(r.status, r.body, '드라이브 목록 조회');   // 401/403 갈라서 (v1.7.0)
      return (readJSON(r.body) || {}).files || [];
    },
    async folder() {
      if (settings.folderId) {
        const found = await this.find(`name = '${FOLDER_NAME}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false`);
        const hit = found.find(f => f.id === settings.folderId) || found[0];
        if (hit) { settings.folderId = hit.id; return hit.id; }
      }
      const found = await this.find(`name = '${FOLDER_NAME}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false`);
      if (found.length) { settings.folderId = found[0].id; save(); return found[0].id; }
      return '';
    },
    async createFolder() {
      const r = await http('POST', `${API}/drive/v3/files?fields=id,name`, {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: FOLDER_NAME, mimeType: 'application/vnd.google-apps.folder' })
      });
      if (r.status !== 200 && r.status !== 201) throw new Error('드라이브 폴더를 만들지 못했습니다 HTTP ' + r.status);
      const id = (readJSON(r.body) || {}).id || '';
      settings.folderId = id; save();
      return id;
    },
    async find(query) {
      const url = `${API}/drive/v3/files?q=${encodeURIComponent(query)}&fields=files(id,name,modifiedTime,size,mimeType)&pageSize=100`;
      const r = await http('GET', url);
      if (r.status !== 200) throw httpFailed(r.status, r.body, '드라이브 목록 조회');   // 401/403 갈라서 (v1.7.0)
      return (readJSON(r.body) || {}).files || [];
    },
    async listFolder(folderId) {
      return await this.find(`'${folderId}' in parents and trashed = false`);
    },
    async download(fileId) {
      const r = await http('GET', `${API}/drive/v3/files/${fileId}?alt=media`);
      if (r.status !== 200) throw httpFailed(r.status, r.body, '드라이브 내려받기');   // 401/403 갈라서 (v1.7.0)
      return r.body;
    },
    async meta(fileId) {
      const r = await http('GET', `${API}/drive/v3/files/${fileId}?fields=id,name,modifiedTime,size`);
      if (r.status !== 200) return null;
      return readJSON(r.body);
    }
  };

  /* ---------------- 병합 규칙 (updatedAt 이 새로운 쪽이 남는다) ---------------- */
  function tombOf(kind, key) {
    const t = (settings.tombstones && settings.tombstones[kind]) || {};
    return Number(t[key]) || 0;
  }
  /** 사진 목록 합치기 — 진 쪽에 있지만 이긴 쪽 기록보다 나중에 찍힌 사진(ts 가 더 큼)만 더한다.
      그렇게 하면 '새로 넣은 사진'은 잃지 않고, '지운 사진'은 되살아나지 않는다. */
  function unionPhotos(base, other, baseTs) {
    if (!base || !other) return base;
    const have = new Set((base.photos || []).map(p => p && p.id).filter(Boolean));
    (other.photos || []).forEach(p => {
      if (p && p.id && !have.has(p.id) && Number(p.ts || 0) > (Number(baseTs) || 0)) {
        base.photos = base.photos || [];
        base.photos.push(p);
        have.add(p.id);
      }
    });
    if (base.weekMemo && other.weekMemo) {
      const h3 = new Set((base.weekMemo.photos || []).map(p => p && p.id).filter(Boolean));
      (other.weekMemo.photos || []).forEach(p => {
        if (p && p.id && !h3.has(p.id) && Number(p.ts || 0) > (Number(baseTs) || 0)) {
          base.weekMemo.photos = base.weekMemo.photos || [];
          base.weekMemo.photos.push(p);
          h3.add(p.id);
        }
      });
    }
    if (base.account && other.account) {
      const h2 = new Set((base.account.photos || []).map(p => p && p.id).filter(Boolean));
      (other.account.photos || []).forEach(p => {
        if (p && p.id && !h2.has(p.id) && Number(p.ts || 0) > (Number(baseTs) || 0)) {
          base.account.photos = base.account.photos || [];
          base.account.photos.push(p);
          h2.add(p.id);
        }
      });
    }
    return base;
  }

  function mergeKind(kind, local, remote, keyName) {
    const L = new Map(), R = new Map();
    (local || []).forEach(r => { if (r && r[keyName]) L.set(r[keyName], r); });
    (remote || []).forEach(r => { if (r && r[keyName]) R.set(r[keyName], r); });
    const keys = new Set([...L.keys(), ...R.keys()]);
    const out = [], pulled = [], dropped = [];
    keys.forEach(k => {
      const l = L.get(k), r = R.get(k);
      const lts = l ? Number(l.updatedAt) || 0 : 0;
      const rts = r ? Number(r.updatedAt) || 0 : 0;
      const tst = tombOf(kind, k);
      if (tst && tst > lts && tst > rts) {           // 양쪽 모두에서 지운 기록
        if (l) dropped.push(k);
        return;
      }
      if (l && !r) { out.push(l); return; }
      if (!l && r) { out.push(r); pulled.push(k); return; }
      const base = rts > lts ? r : l;                    // 드라이브가 더 새것이면 드라이브 기록
      const other = base === r ? l : r;
      out.push(unionPhotos(JSON.parse(JSON.stringify(base)), other, base.updatedAt));
      if (base === r) pulled.push(k);
    });
    return { out, pulled, dropped };
  }

  /** 병합 결과로 이 기기 기록을 맞춘다 (사진은 따로 받는다) */
  async function applyRemote(merged, current) {
    const curDays = new Map((current.days || []).map(d => [d.date, d]));
    const curMonths = new Map((current.months || []).map(m => [m.month, m]));
    const curMemos = new Map((current.memos || []).map(m => [m.month, m]));
    let nDays = 0, nMonths = 0, nMemos = 0;

    for (const d of merged.days) {
      const before = curDays.get(d.date);
      if (before && (Number(before.updatedAt) || 0) === (Number(d.updatedAt) || 0)) continue;
      const rec = JSON.parse(JSON.stringify(d));
      rec.photos = (d.photos || []).map(p => ({ id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0, layout: p.layout || null }));
      if (rec.photos.every(p => !p.layout)) rec.photos.forEach(p => delete p.layout);
      if (rec.account) rec.account.photos = ((d.account && d.account.photos) || []).map(p => ({ id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0 }));
      if (rec.weekMemo && typeof rec.weekMemo === 'object') {
        rec.weekMemo = {
          note: String(rec.weekMemo.note || ''),
          photos: (rec.weekMemo.photos || []).map(p => ({ id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0, layout: p.layout || null })),
          draw: drawRecord(rec.weekMemo.draw)          // ✍️ MEMO 칸 손글씨 (v1.5.7)
        };
        if (!rec.weekMemo.note && !rec.weekMemo.photos.length && !rec.weekMemo.draw) delete rec.weekMemo;
        else if (rec.weekMemo.photos.every(p => !p.layout)) rec.weekMemo.photos.forEach(p => delete p.layout);
      }
      await storePut('days', rec);
      nDays++;
    }
    for (const m of merged.months) {
      const before = curMonths.get(m.month);
      if (before && (Number(before.updatedAt) || 0) === (Number(m.updatedAt) || 0)) continue;
      await storePut('months', JSON.parse(JSON.stringify(m)));
      nMonths++;
    }
    for (const m of merged.memos) {
      const before = curMemos.get(m.month);
      if (before && (Number(before.updatedAt) || 0) === (Number(m.updatedAt) || 0)) continue;
      await storePut('memos', JSON.parse(JSON.stringify(m)));
      nMemos++;
    }
    return { nDays, nMonths, nMemos };
  }

  async function applyDropped(dropped) {
    let n = 0;
    if (dropped.days.length) {
      const photos = [];
      for (const date of dropped.days) {
        const all = await storeAll('photos');
        all.filter(p => p && p.day === date).forEach(p => photos.push(p.id));
      }
      await storeDelMany('days', dropped.days);
      if (photos.length) await storeDelMany('photos', photos);
      n += dropped.days.length;
    }
    if (dropped.months.length) { await storeDelMany('months', dropped.months); n += dropped.months.length; }
    if (dropped.memos.length) { await storeDelMany('memos', dropped.memos); n += dropped.memos.length; }
    return n;
  }

  /* ---------------- 사진 주고받기 (방식 공통, v1.7.0) ----------------
     실제 통신은 backend 가 한다 — 드라이브는 올리는 즉시, GitHub 는 한 커밋에 모아서. */
  /** 이 기기에 없는 사진만 받는다 (한 장 실패는 다음 동기화에서 다시) */
  async function pullPhotosVia(backend, merged, remoteMap) {
    const local = new Set((await storeAll('photos')).map(p => p && p.id).filter(Boolean));
    const seen = new Set();
    const need = [];
    const addNeed = (id, day, cat) => {
      if (!id || local.has(id) || seen.has(id)) return;
      const ref = remoteMap.get(id);
      if (!ref) return;
      seen.add(id);
      need.push({ id, ref, day, cat });
    };
    (merged.days || []).forEach(d => {
      (d.photos || []).forEach(p => addNeed(p && p.id, d.date, 'day'));
      ((d.account && d.account.photos) || []).forEach(p => addNeed(p && p.id, d.date, 'account'));
      ((d.weekMemo && d.weekMemo.photos) || []).forEach(p => addNeed(p && p.id, d.date, 'week'));
    });
    (merged.months || []).forEach(m => (m.items || []).forEach(it => (it.photos || []).forEach(p => addNeed(p && p.id, m.month, 'archive'))));
    (merged.memos || []).forEach(m => (m.items || []).forEach(it => addNeed(it && it.photoId, m.month, 'memo')));

    let n = 0;
    for (const item of need) {
      try {
        const b64 = await backend.getPhoto(item.ref);
        const blob = new Blob([b64ToBytes(b64)], { type: 'image/jpeg' });
        const thumb = await makeThumb(blob);
        let pw = 0, ph = 0;
        try {
          const url = URL.createObjectURL(blob);
          const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
          pw = img.naturalWidth || 0; ph = img.naturalHeight || 0;
          URL.revokeObjectURL(url);
        } catch (e) { /* 크기를 못 재도 사진은 담는다 */ }
        await storePut('photos', {
          id: item.id, day: item.day, cat: item.cat, blob, thumb,
          w: pw, h: ph, ts: Date.now()
        });
        n++;
        if (need.length > 3) setStatus(`사진 ${n}/${need.length}장 받는 중…`);
      } catch (e) { /* 한 장 실패는 다음 동기화에서 다시 시도 */ }
    }
    return n;
  }

  /** 원격에 없는 사진만 올린다 */
  async function pushPhotosVia(backend, writes, merged, haveIds) {
    const wanted = [...photoIdsOf(merged)].filter(id => id && !haveIds.has(id));
    let n = 0;
    for (const id of wanted) {
      const rec = await storeGet('photos', id);
      if (!rec || !rec.blob) continue;
      const bytes = new Uint8Array(await rec.blob.arrayBuffer());
      await backend.addPhoto(writes, id, bytes);
      n++;
      if (wanted.length > 3) setStatus(`사진 ${n}/${wanted.length}장 올리는 중…`);
    }
    return n;
  }

  /* ---------------- 방식 어댑터 (v1.7.0) ----------------
     runSync 는 방식을 모른 채 같은 병합 규칙을 쓰고, 원격 통신만 여기서 갈린다.
       open()            폴더/저장소를 준비하고 지금 상태를 읽는다
       readSync(ctx)     원격의 동기화 JSON 글 (없으면 null)
       listPhotos(ctx)   원격 사진 목록 (id → 참조)
       getPhoto(ref)     사진 한 장 base64
       beginWrites(ctx)  올릴 것을 담을 그릇
       addPhoto(...)     사진 올리기
       writeSync(...)    병합 결과(JSON) 올리기 + 남은 사진 마저 올리기 */
  function driveAdapter() {
    return {
      name: 'drive',
      async open() {
        const found = await drive.folder();
        if (found && settings.folderGate) { settings.folderGate = false; save(); }
        const folderId = found || (await createSyncFolder());
        const files = await drive.listFolder(folderId);
        const syncFile = files.find(f => f.name === SYNC_NAME) || null;
        return { folderId, files, syncFile };
      },
      async readSync(ctx) {
        if (!ctx.syncFile) return null;
        try {
          const text = await drive.download(ctx.syncFile.id);
          ctx.remoteModified = ctx.syncFile.modifiedTime || '';
          return text;
        } catch (e) {
          /* 다른 기기가 파일을 지웠거나 목록이 낡았다 — 한 번 다시 찾아본다 (v1.7.0) */
          const files = await drive.listFolder(ctx.folderId);
          const again = files.find(f => f.name === SYNC_NAME);
          ctx.files = files;
          if (!again) { ctx.syncFile = null; return null; }
          ctx.syncFile = again;
          const text = await drive.download(again.id);
          ctx.remoteModified = again.modifiedTime || '';
          return text;
        }
      },
      listPhotos(ctx) {
        const map = new Map();
        (ctx.files || []).forEach(f => {
          if (f.name && f.name.indexOf(PHOTO_PREFIX) === 0) {
            map.set(f.name.slice(PHOTO_PREFIX.length).replace(/\.[a-z0-9]+$/i, ''), { id: f.id, name: f.name });
          }
        });
        return map;
      },
      async getPhoto(ref) {
        return await httpBinaryB64(`${API}/drive/v3/files/${ref.id}?alt=media`);
      },
      beginWrites(ctx) { return { folderId: ctx.folderId, sent: 0 }; },
      async addPhoto(writes, id, bytes) {
        const r = await uploadFile({ name: PHOTO_PREFIX + id + '.jpg', mime: 'image/jpeg', parentId: writes.folderId, bytes });
        if (r.status !== 200 && r.status !== 201) throw httpFailed(r.status, r.body, '사진 올리기');
        writes.sent++;
      },
      async writeSync(ctx, writes, text) {
        if (text === null) return false;                 // 사진만 올렸다 — JSON 은 그대로 둔다
        const r = await uploadFile({
          name: SYNC_NAME, mime: 'application/json', parentId: ctx.folderId,
          fileId: ctx.syncFile ? ctx.syncFile.id : null, text: text
        });
        if (r.status !== 200 && r.status !== 201) throw httpFailed(r.status, r.body, '동기화 파일 올리기');
        const j = readJSON(r.body) || {};
        if (j.modifiedTime) settings.remoteModified = j.modifiedTime;
        return true;
      },
      sig(ctx) { return ctx.syncFile ? (ctx.syncFile.modifiedTime || '') : ''; }
    };
  }

  /* ───────── GitHub REST — 세 기기 모두 https 로 부른다 (v1.7.0)
     · PC(브라우저)·아이패드(웹)  : 브라우저 fetch (api.github.com 은 CORS 를 허용한다)
     · 폰(안드로이드 WebView)     : file:// 페이지라 fetch 가 막혀 네이티브 다리를 쓴다.
                                   구글 토큰이 붙지 않도록 clientId 는 빈 값으로 넘긴다. */
  async function ghRequest(method, path, opts) {
    opts = opts || {};
    const url = /^https?:/.test(path) ? path : GH_API + path;
    const headers = Object.assign({ Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' }, opts.headers || {});
    const token = (opts.token !== undefined ? opts.token : settings.ghToken) || '';
    if (token) headers.Authorization = 'Bearer ' + token;
    const hasBody = opts.body !== undefined && opts.body !== null;
    const body = hasBody ? (typeof opts.body === 'string' ? opts.body : JSON.stringify(opts.body)) : '';
    if (hasBody && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    if (!IS_WEB && !IS_PC && window.NurungjiBridge && window.NurungjiBridge.http) {
      const w = bridgeWait('http', opts.timeout || 120000);
      window.NurungjiBridge.http(w.id, '', method, url, JSON.stringify(headers), body);
      const r = await w.p;
      return { status: Number(r.status) || 0, text: r.body || '', json: readJSON(r.body) || null };
    }
    let res;
    try {
      res = await fetch(url, { method, headers, body: hasBody ? body : undefined });
    } catch (e) {
      throw new Error('GitHub 에 연결하지 못했습니다 — 인터넷 연결을 확인해 주세요');
    }
    const text = await res.text();
    return { status: res.status, text, json: readJSON(text) || null };
  }
  /** 이진 파일(사진) 받기 → base64 */
  async function ghDownloadB64(url) {
    const headers = { Accept: 'application/vnd.github.raw' };
    if (settings.ghToken) headers.Authorization = 'Bearer ' + settings.ghToken;
    if (!IS_WEB && !IS_PC && window.NurungjiBridge && window.NurungjiBridge.download) {
      const w = bridgeWait('download', 180000);
      window.NurungjiBridge.download(w.id, '', url, JSON.stringify(headers));
      const info = await w.p;
      if (info.status !== 200) throw new Error('사진을 받지 못했습니다 HTTP ' + info.status);
      const parts = [];
      let off = 0;
      while (off < info.size) {
        const b64 = window.NurungjiBridge.cacheRead(w.id, off, 240000);
        if (!b64) break;
        const bytes = b64ToBytes(b64);
        parts.push(bytes);
        off += bytes.length;
      }
      window.NurungjiBridge.cacheClear(w.id);
      const all = new Uint8Array(parts.reduce((n, b) => n + b.length, 0));
      let o = 0;
      for (const b of parts) { all.set(b, o); o += b.length; }
      return bytesToB64(all);
    }
    let res;
    try { res = await fetch(url, { headers }); }
    catch (e) { throw new Error('사진을 받지 못했습니다 — 인터넷 연결을 확인해 주세요'); }
    if (res.status !== 200) throw new Error('사진을 받지 못했습니다 HTTP ' + res.status);
    return bytesToB64(new Uint8Array(await res.arrayBuffer()));
  }
  function ghMessage(r) {
    const j = r && r.json;
    if (!j) return String((r && r.text) || '').replace(/\s+/g, ' ').slice(0, 140);
    let m = j.message || '';
    if (j.errors) m += ' ' + JSON.stringify(j.errors);
    return String(m || '').replace(/\s+/g, ' ').slice(0, 180);
  }
  /** GitHub 오류를 상태에 반영하고 던질 오류를 만든다 — 토큰·권한·한도를 갈라서 (v1.7.0) */
  function ghFail(r, what) {
    const msg = ghMessage(r);
    if (Number(r.status) === 401) {
      settings.ghNeedsConnect = true;
      settings.lastErrorKind = 'auth';
      settings.lastError = 'GitHub 토큰이 거부되었습니다 — 토큰을 다시 넣어 주세요 (HTTP 401' + (msg ? ' · ' + msg : '') + ')';
      save();
      try { paint(); } catch (e) { /* 무시 */ }
      return new Error(settings.lastError);
    }
    if (Number(r.status) === 403 || Number(r.status) === 429) {
      const limited = Number(r.status) === 429 || /rate limit|abuse/i.test(msg);
      settings.blockedUntil = Date.now() + (limited ? 10 * 60 * 1000 : 60 * 1000);
      settings.lastErrorKind = 'blocked';
      settings.lastError = (limited
        ? 'GitHub 요청 한도에 걸렸습니다 — 잠시 뒤 자동으로 다시 시도합니다'
        : 'GitHub 권한이 모자랍니다 — 토큰에 repo 권한이 있는지 확인해 주세요')
        + ' (HTTP ' + r.status + (msg ? ' · ' + msg : '') + ')';
      save();
      try { paint(); } catch (e) { /* 무시 */ }
      return new Error(settings.lastError);
    }
    return new Error((what || 'GitHub') + ' 오류 · HTTP ' + r.status + (msg ? ' · ' + msg : ''));
  }
  function ghSplitRepo(v) {
    const s = String(v || '').trim()
      .replace(/^https?:\/\/github\.com\//i, '')
      .replace(/\.git$/i, '')
      .replace(/^\/+|\/+$/g, '');
    const parts = s.split('/').filter(Boolean);
    if (parts.length < 2) return { owner: '', repo: '' };
    return { owner: parts[0], repo: parts[1] };
  }
  async function ghUserInfo() {
    const r = await ghRequest('GET', '/user');
    if (r.status !== 200) throw ghFail(r, 'GitHub 계정 확인');
    return r.json || {};
  }
  async function ghRepoInfo(owner, repo) {
    const r = await ghRequest('GET', `/repos/${owner}/${repo}`);
    if (r.status === 404) return null;
    if (r.status !== 200) throw ghFail(r, '저장소 확인');
    return r.json || {};
  }
  async function ghCreateRepo(name) {
    const r = await ghRequest('POST', '/user/repos', {
      body: { name: name, private: true, auto_init: true, description: '누룽지 다이어리 동기화 (비공개)' }
    });
    if (r.status !== 200 && r.status !== 201) throw ghFail(r, '저장소 만들기');
    return r.json || {};
  }
  async function ghHeadSha(owner, repo, branch) {
    const r = await ghRequest('GET', `/repos/${owner}/${repo}/git/ref/heads/${encodeURIComponent(branch)}`);
    if (r.status === 404) return '';
    if (r.status !== 200) throw ghFail(r, '저장소 상태 확인');
    return ((r.json || {}).object || {}).sha || '';
  }
  async function ghTreeMap(owner, repo, sha) {
    const r = await ghRequest('GET', `/repos/${owner}/${repo}/git/trees/${sha}?recursive=1`);
    if (r.status !== 200) throw ghFail(r, '저장소 파일 목록');
    const map = new Map();
    ((r.json || {}).tree || []).forEach(it => {
      if (it && it.type === 'blob' && it.path) map.set(it.path, { sha: it.sha, size: it.size || 0 });
    });
    return map;
  }
  /** 커밋 sha → 그 커밋의 트리 sha (trees API 는 트리 sha 를 받는다) */
  async function ghCommitTree(owner, repo, sha) {
    const r = await ghRequest('GET', `/repos/${owner}/${repo}/git/commits/${sha}`);
    if (r.status !== 200) throw ghFail(r, '커밋 확인');
    return ((r.json || {}).tree || {}).sha || '';
  }
  /** 지금 저장소의 파일 목록 (커밋 sha 로 바로 부르면 트리 sha 로 바꿔서) */
  async function ghTreeAt(owner, repo, commitSha) {
    if (!commitSha) return new Map();
    const treeSha = await ghCommitTree(owner, repo, commitSha);
    return treeSha ? await ghTreeMap(owner, repo, treeSha) : new Map();
  }
  async function ghBlobB64(owner, repo, sha) {
    const r = await ghRequest('GET', `/repos/${owner}/${repo}/git/blobs/${sha}`);
    if (r.status !== 200) throw ghFail(r, '저장소 파일 읽기');
    const j = r.json || {};
    if (j.encoding === 'base64' && typeof j.content === 'string') return j.content.replace(/\s+/g, '');
    return bytesToB64(new TextEncoder().encode(String(j.content || '')));
  }
  /** 파일 여러 개를 커밋 하나로 올린다 (Git Data API — 1MB 넘는 사진도 그대로) */
  async function ghCreateCommit(owner, repo, branch, baseSha, message, files) {
    if (!files || !files.length) return baseSha;
    const tree = [];
    for (const f of files) {
      const r = await ghRequest('POST', `/repos/${owner}/${repo}/git/blobs`, { body: { content: f.b64, encoding: 'base64' } });
      if (r.status !== 201 && r.status !== 200) throw ghFail(r, '파일 올리기');
      tree.push({ path: f.path, mode: '100644', type: 'blob', sha: (r.json || {}).sha });
    }
    const cr = await ghRequest('GET', `/repos/${owner}/${repo}/git/commits/${baseSha}`);
    if (cr.status !== 200) throw ghFail(cr, '기준 커밋 확인');
    const baseTree = ((cr.json || {}).tree || {}).sha;
    const tr = await ghRequest('POST', `/repos/${owner}/${repo}/git/trees`, { body: { base_tree: baseTree, tree: tree } });
    if (tr.status !== 201 && tr.status !== 200) throw ghFail(tr, '파일 목록(트리) 만들기');
    const cm = await ghRequest('POST', `/repos/${owner}/${repo}/git/commits`, {
      body: { message: message, tree: (tr.json || {}).sha, parents: [baseSha] }
    });
    if (cm.status !== 201 && cm.status !== 200) throw ghFail(cm, '커밋 만들기');
    const newSha = (cm.json || {}).sha;
    const up = await ghRequest('PATCH', `/repos/${owner}/${repo}/git/refs/heads/${encodeURIComponent(branch)}`,
      { body: { sha: newSha, force: false } });
    if (up.status !== 200) {
      if (up.status === 422 || up.status === 409) {
        throw Object.assign(new Error('다른 기기가 먼저 올렸습니다 — 다시 맞춥니다'), { conflict: true });
      }
      throw ghFail(up, '저장소에 반영');
    }
    return newSha;
  }

  function githubAdapter() {
    const st = { owner: '', repo: '', branch: 'main' };
    return {
      name: 'github',
      async open() {
        if (!settings.ghToken) throw new Error('GitHub 토큰을 먼저 넣고 [연결]을 눌러 주세요');
        const hu = await ghUserInfo();
        const login = hu.login || '';
        settings.ghLogin = login;
        let parts = ghSplitRepo(settings.ghRepo);
        let owner = parts.owner;
        let repo = parts.repo;
        let autoMade = false;
        if (!owner || !repo) {
          owner = login;
          repo = 'Nurungji-Diary-Sync';
        }
        let info = await ghRepoInfo(owner, repo);
        if (!info) {
          if (owner !== login) throw new Error(owner + '/' + repo + ' 저장소를 찾지 못했습니다 — 소유자/저장소명을 확인해 주세요');
          info = await ghCreateRepo(repo);
          autoMade = true;
        }
        if (info.private === false) {
          throw new Error('공개 저장소에는 기록을 올릴 수 없습니다 — 비공개 저장소를 만들어 주세요 (' + owner + '/' + repo + ')');
        }
        st.owner = owner;
        st.repo = repo;
        st.branch = info.default_branch || settings.ghBranch || 'main';
        settings.ghLogin = login;
        settings.ghRepo = owner + '/' + repo;
        settings.ghBranch = st.branch;
        settings.ghNeedsConnect = false;
        const head = await ghHeadSha(owner, repo, st.branch);
        const tree = head ? await ghTreeAt(owner, repo, head) : new Map();
        if (autoMade) toast('GitHub 에 비공개 저장소 ' + owner + '/' + repo + ' 를 만들었습니다', 4600);
        return { owner, repo, branch: st.branch, head, tree };
      },
      async readSync(ctx) {
        const f = (ctx.tree || new Map()).get(GH_SYNC_PATH);
        if (!f) return null;
        const b64 = await ghBlobB64(ctx.owner, ctx.repo, f.sha);
        return new TextDecoder().decode(b64ToBytes(b64));
      },
      listPhotos(ctx) {
        const map = new Map();
        const head = GH_PHOTO_DIR + '/' + PHOTO_PREFIX;
        (ctx.tree || new Map()).forEach((v, path) => {
          if (String(path).indexOf(head) === 0) {
            const id = String(path).slice(head.length).replace(/\.[a-z0-9]+$/i, '');
            map.set(id, { path: path, sha: v.sha, size: v.size });
          }
        });
        return map;
      },
      async getPhoto(ref) {
        return await ghDownloadB64(`${GH_API}/repos/${st.owner}/${st.repo}/git/blobs/${ref.sha}`);
      },
      beginWrites(ctx) { return { ctx: ctx, files: [], bytes: 0, sent: 0 }; },
      async flush(writes) {
        if (!writes.files.length) return;
        const batch = writes.files.splice(0, writes.files.length);
        writes.bytes = 0;
        const msg = '누룽지 다이어리 · 사진 ' + batch.length + '장 (' + settings.deviceName + ')';
        let sha;
        try {
          sha = await ghCreateCommit(st.owner, st.repo, st.branch, writes.ctx.head, msg, batch);
        } catch (e) {
          if (!(e && e.conflict)) throw e;
          /* 다른 기기가 먼저 올렸다 — 최신 커밋 위에 한 번만 다시 얹는다 (v1.7.0) */
          const head = await ghHeadSha(st.owner, st.repo, st.branch);
          writes.ctx.head = head;
          sha = await ghCreateCommit(st.owner, st.repo, st.branch, head, msg, batch);
        }
        writes.ctx.head = sha;
        settings.ghHead = sha;
        save();
      },
      async addPhoto(writes, id, bytes) {
        writes.files.push({ path: GH_PHOTO_DIR + '/' + PHOTO_PREFIX + id + '.jpg', b64: bytesToB64(bytes) });
        writes.bytes += bytes.length;
        writes.sent++;
        if (writes.files.length >= GH_BATCH_FILES || writes.bytes >= GH_BATCH_BYTES) await this.flush(writes);
      },
      async writeSync(ctx, writes, text) {
        await this.flush(writes);
        if (text === null) return false;
        const b64 = bytesToB64(new TextEncoder().encode(text));
        const msg = '누룽지 다이어리 · 기록 동기화 (' + settings.deviceName + ')';
        let sha;
        try {
          sha = await ghCreateCommit(st.owner, st.repo, st.branch, ctx.head, msg, [{ path: GH_SYNC_PATH, b64: b64 }]);
        } catch (e) {
          if (!(e && e.conflict)) throw e;
          const head = await ghHeadSha(st.owner, st.repo, st.branch);
          ctx.head = head;
          sha = await ghCreateCommit(st.owner, st.repo, st.branch, head, msg, [{ path: GH_SYNC_PATH, b64: b64 }]);
        }
        ctx.head = sha;
        settings.ghHead = sha;
        return true;
      },
      sig(ctx) { return ctx.head || ''; }
    };
  }

  /* ---------------- 동기화 본체 ---------------- */
  let running = null, again = false, lastCheck = 0;

  function setStatus(text, cls) {
    const el = $('#syncInfo');
    if (el) { el.textContent = text; el.classList.toggle('warn', cls === 'warn'); }
  }

  /** 동기화 폴더가 없을 때 새로 만든다.
      웹(drive.file)은 다른 기기(폰·PC)가 만든 폴더가 보이지 않을 수 있다 — 그때
      같은 이름의 폴더를 또 만들면 기기끼리 내용이 갈라지므로, 만들지 않고 안내한다 (v1.5.0)
      v1.5.4 — 안내 문구만 띄우지 않고, 동기화 카드 안의 안내 판(#syncFolderGate)에서
      '드라이브 전체 보기(drive)'로 한 번에 바꾸고 다시 연결하거나, 정말 새로 시작할 때만
      '새 폴더 만들기'를 고르게 한다. */
  async function createSyncFolder() {
    if (IS_WEB && settings.webScope !== 'full') {
      settings.folderGate = true;
      save();
      paint();
      // 고급 설정의 권한 칸도 함께 보여 준다 — 두 곳 어디서든 고칠 수 있게
      const box = $('#syncClientBox');
      if (box) box.open = true;
      throw new Error("드라이브에서 '누룽지 다이어리 동기화' 폴더를 찾지 못했습니다 — 권한을 '드라이브 전체 보기'로 바꾸고 다시 연결해 주세요");
    }
    settings.folderGate = false;
    save();
    return await drive.createFolder();
  }

  async function runSync(opts) {
    opts = opts || {};
    if (running) { again = true; return running; }
    const github = settings.provider !== 'drive';
    if (github) {
      if (!settings.ghToken) {
        setStatus('GitHub 토큰을 넣고 [연결]을 눌러 주세요 (아래 GitHub 칸)', 'warn');
        if (!opts.silent) toast('GitHub 토큰을 먼저 넣어 주세요');
        return null;
      }
      if (settings.ghNeedsConnect) {
        setStatus('GitHub 토큰이 거부되었습니다 — [다시 연결]을 눌러 주세요', 'warn');
        if (!opts.silent) toast(settings.lastError || 'GitHub 토큰을 다시 넣어 주세요', 5200);
        return { ok: false, error: settings.lastError };
      }
    } else {
      const c = cfg();
      if (!c.clientId) {
        setStatus('동기화하려면 구글 클라이언트 ID가 필요합니다 (아래 고급 설정)', 'warn');
        if (!opts.silent) toast('동기화 클라이언트 ID가 없습니다');
        return null;
      }
      /* 토큰이 죽었으면 자동 동기화를 멈추고 [다시 연결] 안내만 남긴다 (v1.5.9) */
      if (settings.needsReconnect) {
        setStatus('구글 연결이 만료되었습니다 — [다시 연결]을 눌러 주세요', 'warn');
        if (!opts.silent) toast(settings.lastError || '구글 연결이 만료되었습니다', 5200);
        return { ok: false, error: settings.lastError };
      }
    }
    /* 403·429 로 막힌 뒤에는 잠시 자동 동기화를 멈춘다 — 같은 실패를 20초마다 되풀이하지 않게 (v1.7.0) */
    if (settings.blockedUntil && Date.now() < settings.blockedUntil) {
      setStatus(settings.lastError || '잠시 뒤 다시 시도합니다', 'warn');
      return { ok: false, error: settings.lastError, skipped: true };
    }
    running = (async () => {
      try {
        setStatus('동기화 중…');
        const backend = github ? githubAdapter() : driveAdapter();
        const ctx = await backend.open();

        let remote = { days: [], months: [], memos: [] };
        let remotePrefs = null;
        const rawText = await backend.readSync(ctx);
        if (rawText) {
          const obj = readJSON(rawText);
          if (obj && (obj.days || obj.months || obj.memos)) {
            remote = { days: obj.days || [], months: obj.months || [], memos: obj.memos || [] };
            remotePrefs = (obj.prefs && typeof obj.prefs === 'object') ? obj.prefs : null;
            if (obj.tombstones) {
              ['days', 'months', 'memos'].forEach(k => {
                const t = obj.tombstones[k] || {};
                Object.keys(t).forEach(key => {
                  const ts = Number(t[key]) || 0;
                  if (ts > tombOf(k, key)) settings.tombstones[k][key] = ts;
                });
              });
            }
          } else {
            throw new Error('동기화 파일을 읽을 수 없습니다');
          }
        }

        const local = await buildLocal();
        const md = mergeKind('days', local.days, remote.days, 'date');
        const mm = mergeKind('months', local.months, remote.months, 'month');
        const mo = mergeKind('memos', local.memos, remote.memos, 'month');
        const merged = { days: md.out, months: mm.out, memos: mo.out };

        /* 📋 일간 화면 항목 설정도 함께 맞춘다 (v1.5.9) — 바꾼 시각이 더 새것이 이긴다 */
        const localPrefs = localPrefsOf();
        let prefsNewer = !remotePrefs && Number(localPrefs.updatedAt || 0) > 0;
        if (remotePrefs) {
          const rts = Number(remotePrefs.updatedAt || 0);
          const lts = Number(localPrefs.updatedAt || 0);
          if (rts > lts) applyPrefsToApp(remotePrefs);
          else if (lts > rts) prefsNewer = true;
        }

        // 이 기기에서 지운 기록 표시 (앱에서 지운 날짜를 알아챈다)
        const knownBefore = settings.known || { days: [], months: [], memos: [] };
        const nowKeys = { days: local.days.map(d => d.date), months: local.months.map(m => m.month), memos: local.memos.map(m => m.month) };
        const vanished = {
          days: (knownBefore.days || []).filter(k => nowKeys.days.indexOf(k) < 0),
          months: (knownBefore.months || []).filter(k => nowKeys.months.indexOf(k) < 0),
          memos: (knownBefore.memos || []).filter(k => nowKeys.memos.indexOf(k) < 0)
        };
        const vanishedCount = vanished.days.length + vanished.months.length + vanished.memos.length;
        const knownCount = (knownBefore.days || []).length;
        let massDelete = false;
        if (vanishedCount > 0) {
          // 3건 이하이거나 전체의 20% 미만일 때만 '지움'으로 본다.
          // (기록 전체를 지운 경우엔 드라이브 쪽 기록을 되살리는 편이 안전하다)
          if (vanishedCount > 3 && vanishedCount > Math.max(3, knownCount * 0.2)) massDelete = true;
          if (!massDelete) {
            const ts = Date.now();
            vanished.days.forEach(k => { settings.tombstones.days[k] = ts; });
            vanished.months.forEach(k => { settings.tombstones.months[k] = ts; });
            vanished.memos.forEach(k => { settings.tombstones.memos[k] = ts; });
          }
        }
        settings.known = nowKeys;

        // 지움 표시 반영 — 병합에서 빠진 기록(지움 표시가 더 새것)은 이 기기에서도 지운다
        const dropNow = { days: md.dropped.slice(), months: mm.dropped.slice(), memos: mo.dropped.slice() };
        ['days', 'months', 'memos'].forEach(kind => {
          const keyName = kind === 'days' ? 'date' : 'month';
          merged[kind] = merged[kind].filter(rec => {
            const t = tombOf(kind, rec[keyName]);
            if (t && t > (Number(rec.updatedAt) || 0)) { dropNow[kind].push(rec[keyName]); return false; }
            return true;
          });
        });

        // 이 기기 기록 맞추기
        const pulled = await applyRemote(merged, local);
        const droppedN = await applyDropped(dropNow);

        // 사진 주고받기 (방식 공통)
        const remotePhotos = backend.listPhotos(ctx);
        const gotPhotos = await pullPhotosVia(backend, merged, remotePhotos);
        const writes = backend.beginWrites(ctx);
        const sentPhotos = await pushPhotosVia(backend, writes, merged, new Set(remotePhotos.keys()));

        // 합쳐진 기록 올리기 (바뀐 것이 있을 때만) — GitHub 는 사진과 함께 커밋 하나로
        const changed = md.pulled.length + mm.pulled.length + mo.pulled.length + droppedN + vanishedCount > 0;
        const localNewer = merged.days.some(d => {
          const r = remote.days.find(x => x.date === d.date);
          return !r || (Number(d.updatedAt) || 0) > (Number(r.updatedAt) || 0);
        }) || merged.months.some(m => {
          const r = remote.months.find(x => x.month === m.month);
          return !r || (Number(m.updatedAt) || 0) > (Number(r.updatedAt) || 0);
        }) || merged.memos.some(m => {
          const r = remote.memos.find(x => x.month === m.month);
          return !r || (Number(m.updatedAt) || 0) > (Number(r.updatedAt) || 0);
        }) || vanishedCount > 0 || !rawText;

        const needJson = localNewer || changed || prefsNewer;
        let uploaded = false;
        if (needJson || sentPhotos) {
          const payload = {
            app: 'nurungji-weekly-diary-sync', version: 1, appVersion: VERSION,
            provider: github ? 'github' : 'drive',
            device: settings.deviceName, deviceId: settings.deviceId,
            exportedAt: nowIso(),
            prefs: localPrefsOf(),                  // 📋 일간 항목 설정 (v1.5.9)
            days: merged.days, months: merged.months, memos: merged.memos,
            tombstones: settings.tombstones
          };
          uploaded = await backend.writeSync(ctx, writes, needJson ? JSON.stringify(payload) : null);
        }
        if (github && ctx.head) settings.ghHead = ctx.head;

        settings.lastSyncAt = Date.now();
        if (github) settings.ghLastSyncAt = settings.lastSyncAt;
        clearReconnect();               // 성공하면 '다시 연결 필요'·'잠시 멈춤' 상태를 푼다
        settings.sig = await localSig();
        save();
        const parts = [`마지막 동기화 · ${fmtTime(settings.lastSyncAt)}`];
        if (pulled.nDays + pulled.nMonths + pulled.nMemos + droppedN) parts.push(`받음 ${pulled.nDays + pulled.nMonths + pulled.nMemos + droppedN}건`);
        if (gotPhotos) parts.push(`사진 ${gotPhotos}장 받음`);
        if (sentPhotos) parts.push(`사진 ${sentPhotos}장 올림`);
        if (uploaded && !pulled.nDays && !pulled.nMonths && !pulled.nMemos) parts.push('올려 둠');
        if (!gotPhotos && !sentPhotos && !pulled.nDays && !pulled.nMonths && !pulled.nMemos && !uploaded) parts.push('이미 같음');
        if (massDelete) parts.push('※ 이 기기 기록이 크게 줄어 자동 삭제는 하지 않았습니다');
        setStatus(parts.join(' · '));
        paint();
        if (pulled.nDays + pulled.nMonths + pulled.nMemos > 0) {
          refreshViews();
          if (!opts.silent) toast(`${github ? 'GitHub' : '드라이브'}에서 ${pulled.nDays + pulled.nMonths + pulled.nMemos}건을 받았습니다`);
        } else if (!opts.silent && !gotPhotos && !sentPhotos) {
          toast('동기화 완료 · 이미 같습니다');
        } else if (!opts.silent) {
          toast('동기화 완료');
        }
        return { ok: true };
      } catch (e) {
        settings.lastError = e.message || String(e);
        save();
        setStatus('동기화 실패 · ' + settings.lastError, 'warn');
        if (!opts.silent) toast('동기화 실패: ' + settings.lastError, 5000);
        return { ok: false, error: settings.lastError };
      } finally {
        running = null;
        if (again) { again = false; setTimeout(() => runSync({ silent: true }), 800); }
      }
    })();
    return running;
  }

  /** 원격이 바뀌었는지만 가벼게 본다 (GitHub = 커밋 sha / 드라이브 = modifiedTime) */
  async function checkRemote() {
    if (!isConnected() || running) return false;
    if (settings.blockedUntil && Date.now() < settings.blockedUntil) return false;
    lastCheck = Date.now();
    try {
      if (settings.provider !== 'drive') {
        const parts = ghSplitRepo(settings.ghRepo);
        if (!parts.owner || !parts.repo || !settings.ghToken) return false;
        const head = await ghHeadSha(parts.owner, parts.repo, settings.ghBranch || 'main');
        if (head && head !== settings.ghHead) { await runSync({ silent: true }); return true; }
        return false;
      }
      const folderId = settings.folderId || (await drive.folder());
      if (!folderId) return false;
      const files = await drive.listFolder(folderId);
      const f = files.find(x => x.name === SYNC_NAME);
      if (!f) { await runSync({ silent: true }); return true; }
      if (f.modifiedTime && f.modifiedTime !== settings.remoteModified) {
        await runSync({ silent: true });
        return true;
      }
      return false;
    } catch (e) { return false; }
  }

  function refreshViews() {
    try {
      // 지금 보고 있는 보기를 그대로 다시 그린다 (v1.3.8)
      // — 예전에는 `.tab.active` 를 찾았는데 탭의 선택 표시는 `.on` 이라 늘 못 찾고
      //   주간 탭을 눌러 버려서, 기록을 받으면 화면이 주간 보기로 튀었다.
      const ae = document.activeElement;
      const typing = ae && (ae.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName || ''));
      if (typing) return;                       // 글자를 쓰는 중이면 손대지 않는다
      const tab = document.querySelector('.tab.on') || document.querySelector('.tab.active');
      if (tab) { tab.click(); return; }
      window.dispatchEvent(new Event('resize'));
    } catch (e) { /* 무시 */ }
  }

  /* ---------------- 연결 ---------------- */
  function isConnected() {
    /* GitHub 는 '토큰 + 저장소 + 확인된 계정' 이 있으면 연결된 것으로 본다 (v1.7.0) */
    if (settings.provider !== 'drive') {
      return !!(settings.ghToken && settings.ghRepo && settings.ghLogin) && !settings.ghNeedsConnect;
    }
    /* 토큰이 죽어 다시 승인이 필요한 상태면 연결된 것으로 보지 않는다 (v1.5.9)
       — 그래야 자동 동기화가 같은 실패를 20초마다 반복하지 않고,
         카드가 붉은 [다시 연결] 버튼으로 바뀌어 사용자가 바로 풀 수 있다. */
    if (settings.needsReconnect) return false;
    if (IS_WEB) return !!webToken();
    if (IS_PC) return !!window.__syncConnected;
    try { return !!(window.NurungjiBridge && window.NurungjiBridge.googleConnected(syncClientId())); } catch (e) { return false; }
  }

  async function pcApi(path, body) {
    const res = await pcFetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { method: 'GET' }, 45000);
    return await res.json();
  }

  /* --------- 웹(아이패드) 승인 — 구글 승인 화면으로 넘어갔다 돌아온다 ---------
     response_type=token 이라 클라이언트 보안 비밀이 필요 없고, 오가는 서버도 없다.
     돌아온 주소의 #access_token 은 boot() 에서 읽어 저장한다. */
  function webAuthUrl(clientId, state) {
    const p = new URLSearchParams({
      client_id: clientId,
      redirect_uri: webRedirectUri(),
      response_type: 'token',
      scope: webScopes(),
      state,
      /* include_granted_scopes 는 넣지 않는다 (v1.5.6b)
         같은 OAuth 클라이언트로 다른 앱(쇼츠메이커의 youtube.upload 등)까지 승인해 두면,
         '이미 받은 권한까지 함께' 요청하게 되어 구글이
         「drive.file 과 youtube.upload 는 함께 요청할 수 없다」는 400 invalid_request 로 막는다. */
      prompt: 'select_account'
    });
    return 'https://accounts.google.com/o/oauth2/v2/auth?' + p.toString();
  }

  function connectWeb() {
    const c = cfg();
    if (!c.clientId) {
      if ($('#syncClientBox')) $('#syncClientBox').open = true;
      toast('동기화 클라이언트 ID를 먼저 넣어 주세요');
      return false;
    }
    const state = 'w' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
    try {
      localStorage.setItem(WEB_PENDING, JSON.stringify({ state, at: Date.now(), clientId: c.clientId, scope: settings.webScope }));
    } catch (e) { /* 저장 못 해도 승인은 진행 — 돌아올 때 확인값만 못 본다 */ }
    setStatus('구글 승인 화면으로 이동합니다…');
    location.assign(webAuthUrl(c.clientId, state));
    return true;
  }

  /** 승인하고 돌아온 주소(#access_token=…) 를 처리한다 — 처리했으면 true */
  async function handleWebReturn() {
    const hash = location.hash || '';
    const search = location.search || '';
    const readParams = s => { try { return new URLSearchParams(s); } catch (e) { return null; } };
    const hp = hash.length > 1 ? readParams(hash.slice(1)) : null;
    const sp = /[?&](error|code|access_token)=/.test(search) ? readParams(search) : null;
    const p = (hp && (hp.get('access_token') || hp.get('error'))) ? hp : sp;
    if (!p) return false;
    const err = p.get('error');
    if (!p.get('access_token') && !err) return false;
    // 주소창에서 토큰·오류값을 지운다 (기록·북마크에 남지 않게)
    try { history.replaceState(null, '', location.pathname); } catch (e) { /* 무시 */ }
    const pending = readJSON(localStorage.getItem(WEB_PENDING)) || {};
    try { localStorage.removeItem(WEB_PENDING); } catch (e) { /* 무시 */ }
    if (err) {
      const msg = err === 'access_denied' ? '구글 승인을 취소하셨습니다'
        : err === 'unsupported_response_type' ? "구글 승인 형식이 맞지 않습니다 — 클라이언트 유형이 '웹 애플리케이션'인지 확인해 주세요"
          : ('구글 승인 실패 — ' + err);
      settings.lastError = '';
      save(); paint();
      toast(msg, 5200);
      setStatus(msg, 'warn');
      return true;
    }
    if (!pending.state || p.get('state') !== pending.state) {
      toast('구글 승인 확인값이 맞지 않아 연결하지 않았습니다 — 다시 연결해 주세요', 5000);
      return true;
    }
    WEB = {
      token: p.get('access_token') || '',
      expiresAt: Date.now() + Math.max(60, Number(p.get('expires_in') || 3600) - 60) * 1000,
      email: '',
      scope: p.get('scope') || '',
      at: Date.now()
    };
    webSave();
    settings.lastError = '';
    save(); paint();
    toast('구글 연결 완료 — 이제 드라이브와 맞춥니다', 3200);
    // 누가 연결됐는지 (이메일) — 실패해도 동기화에는 지장이 없다
    try {
      const r = await http('GET', `${API}/oauth2/v3/userinfo`);
      if (r.status === 200) {
        const j = readJSON(r.body) || {};
        if (j.email) { WEB.email = j.email; webSave(); settings.email = j.email; save(); }
      }
    } catch (e) { /* 무시 */ }
    paint();
    runSync({ silent: true });
    return true;
  }

  async function connect() {
    if (IS_WEB) return connectWeb();
    const c = cfg();
    if (!c.clientId) {
      const box = $('#syncClientBox');
      if (box) box.open = true;
      toast('동기화 클라이언트 ID를 먼저 넣어 주세요');
      return false;
    }
    if (IS_PC) {
      setStatus('브라우저에서 구글 계정을 고르고 승인해 주세요…');
      try {
        const r = await pcApi('/api/oauth/start', { clientId: c.clientId, clientSecret: c.clientSecret });
        if (!r.ok) throw new Error(r.error || '연결을 시작할 수 없습니다');
        window.open(r.url, 'nurungji_oauth', 'width=520,height=720');
        for (let i = 0; i < 180; i++) {
          await sleep(1000);
          const s = await pcApi('/api/oauth/status');
          if (s.connected) {
            window.__syncConnected = true;
            settings.email = s.email || '';
            save(); paint();
            toast('구글 연결 완료' + (s.email ? ' · ' + s.email : ''));
            runSync({ silent: true });
            return true;
          }
          if (s.error) throw new Error(s.error);
        }
        throw new Error('연결 시간이 지났습니다. 다시 시도해 주세요');
      } catch (e) {
        setStatus('연결 실패 · ' + e.message, 'warn');
        toast('연결 실패: ' + e.message, 5000);
        return false;
      }
    }
    try {
      const w = bridgeWait('oauth', 200000);
      window.NurungjiBridge.googleConnect(w.id, c.clientId, c.clientSecret || '', SCOPES);
      const res = await w.p;
      clearReconnect();                 // 다시 연결되면 실패 상태를 푼다 (v1.5.9)
      settings.email = res.email || '';
      save(); paint();
      toast('구글 연결 완료' + (res.email ? ' · ' + res.email : ''));
      runSync({ silent: true });
      return true;
    } catch (e) {
      const msg = /client_secret|invalid_client/i.test(e.message)
        ? '보안 비밀(GOCSPX-…)이 필요합니다 — 고급 설정에 붙여넣어 주세요'
        : e.message;
      setStatus('연결 실패 · ' + msg, 'warn');
      toast('연결 실패: ' + msg, 5200);
      if ($('#syncClientBox')) $('#syncClientBox').open = true;
      return false;
    }
  }

  async function disconnect() {
    if (IS_WEB) {
      const token = WEB.token;
      WEB = { token: '', expiresAt: 0, email: '', scope: '', at: WEB.at || 0 };
      webSave();
      settings.email = '';
      settings.lastError = '';
      clearReconnect();
      save(); paint();
      setStatus('연결을 해제했습니다');
      // 구글 쪽 권한도 돌려준다 (실패해도 이 기기에서는 이미 지웠다)
      if (token) {
        try {
          await fetch('https://oauth2.googleapis.com/revoke?token=' + encodeURIComponent(token),
            { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' } });
        } catch (e) { /* 무시 */ }
      }
      return;
    }
    if (IS_PC) {
      await pcApi('/api/oauth/disconnect', {});
      window.__syncConnected = false;
    } else {
      try { window.NurungjiBridge.googleDisconnect(syncClientId()); } catch (e) { /* 무시 */ }
    }
    settings.email = '';
    clearReconnect();
    save(); paint();
    setStatus('연결을 해제했습니다');
  }

  /* ---------------- GitHub 연결 (v1.7.0) ----------------
     토큰과 저장소를 확인하고, 저장소가 없으면 비공개로 하나 만들어 준다.
     한 번만 해 두면 만료가 없다 — 7일마다 다시 승인할 일이 없다. */
  function ghInput(id) { const el = $('#' + id); return el ? String(el.value || '') : ''; }

  async function ghConnect() {
    const token = (ghInput('ghToken') || settings.ghToken || '').trim();
    const repoIn = (ghInput('ghRepo') || '').trim();
    if (!token) {
      toast('GitHub 토큰을 먼저 넣어 주세요 (아래 1번 안내)', 4600);
      return false;
    }
    settings.provider = 'github';
    settings.ghToken = token;
    settings.ghNeedsConnect = false;
    if (repoIn) settings.ghRepo = repoIn;
    save();
    setStatus('GitHub 저장소를 확인하는 중…');
    try {
      const u = await ghUserInfo();
      settings.ghLogin = u.login || '';
      const parts = ghSplitRepo(settings.ghRepo);
      let owner = parts.owner;
      let name = parts.repo;
      if (!owner || !name) { owner = settings.ghLogin; name = 'Nurungji-Diary-Sync'; }
      let info = await ghRepoInfo(owner, name);
      if (!info) {
        if (owner !== settings.ghLogin) throw new Error(owner + '/' + name + ' 저장소를 찾지 못했습니다 — 소유자/저장소명을 확인해 주세요');
        info = await ghCreateRepo(name);
        toast('비공개 저장소 ' + owner + '/' + name + ' 를 만들었습니다', 4600);
      }
      if (info.private === false) {
        throw new Error('공개 저장소입니다 — 기록은 비공개 저장소에만 올립니다. 저장소를 비공개로 바꾸거나 이름을 새로 넣어 주세요');
      }
      settings.ghRepo = owner + '/' + name;
      settings.ghBranch = info.default_branch || settings.ghBranch || 'main';
      clearReconnect();
      save(); paint();
      setStatus('GitHub 연결됨 · ' + settings.ghLogin + ' · ' + settings.ghRepo);
      toast('GitHub 연결 완료 · ' + settings.ghRepo, 3600);
      runSync({ silent: true });
      return true;
    } catch (e) {
      settings.lastError = e.message || String(e);
      settings.lastErrorKind = 'config';
      save(); paint();
      setStatus('연결 실패 · ' + settings.lastError, 'warn');
      toast('GitHub 연결 실패: ' + settings.lastError, 5400);
      return false;
    }
  }

  function ghDisconnect() {
    settings.ghToken = '';
    settings.ghLogin = '';
    settings.ghHead = '';
    settings.ghNeedsConnect = false;
    settings.lastError = '';
    settings.lastErrorDetail = '';
    settings.lastErrorKind = '';
    settings.blockedUntil = 0;
    save(); paint();
    setStatus('GitHub 연결을 해제했습니다 — 저장소에 있던 기록은 지우지 않았습니다');
  }

  /** 동기화 방식 바꾸기 — 기록은 이 기기에 그대로 있고, 고른 방식으로 이어서 맞춘다 */
  function setProvider(p) {
    settings.provider = p === 'drive' ? 'drive' : 'github';
    settings.lastError = '';
    settings.lastErrorDetail = '';
    settings.lastErrorKind = '';
    settings.blockedUntil = 0;
    save();
    paint();
    const gh = settings.provider !== 'drive';
    setStatus(gh
      ? (isConnected() ? 'GitHub 동기화를 씁니다' : 'GitHub 토큰을 넣고 [연결]을 눌러 주세요')
      : (isConnected() ? '구글 드라이브 동기화를 씁니다' : '구글 계정으로 [연결]해 주세요'));
    if (isConnected()) runSync({ silent: true });
  }

  /* ---------------- 화면 (백업 화면 안에 카드로 붙는다) ---------------- */
  function cardHtml() {
    const web = IS_WEB;
    return `
      <section class="sect sect-sync" id="sectSync">
        <div class="sect-title">☁️ ${web ? '아이패드 ↔ 폰 · PC 동기화' : '폰 ↔ PC 동기화'} <span class="tag" id="syncTag">자동</span></div>
        <p class="sect-desc">기록과 사진을 한 곳에 모아 두고 폰·PC${web ? '·아이패드' : ''}가 서로 최신 내용을 맞춥니다. <b>GitHub 비공개 저장소</b>는 한 번만 넣으면 <b>만료가 없고</b>(추천), <b>구글 드라이브</b>는 동의 화면이 ‘테스트 중’이라 <b>7일마다</b> 다시 승인해야 합니다.</p>
        <div class="seg" id="syncProviderSeg">
          <button class="seg-btn" data-prov="github">GitHub 비공개 저장소 · 추천</button>
          <button class="seg-btn" data-prov="drive">구글 드라이브 · 7일</button>
        </div>

        <div id="ghPanel">
          <div class="google-card" id="ghCard">
            <span class="gc-icon">🐙</span>
            <span class="gc-body">
              <span class="gc-title" id="ghState">연결 안 됨</span>
              <span class="gc-sub" id="ghSub">토큰을 한 번 넣으면 계속 씁니다 (만료 없음)</span>
            </span>
            <button class="btn solid gc-btn" id="ghConnectBtn">연결</button>
          </div>
          <label class="field">
            <span class="field-label">1) GitHub 토큰 (PAT)</span>
            <input type="password" id="ghToken" class="text-input" placeholder="ghp_… / github_pat_…" spellcheck="false" autocomplete="off">
          </label>
          <div class="field-note">토큰은 <b>이 기기 안에만</b> 저장되고, 저장소·동기화 파일·공개 릴리즈 어디에도 들어가지 않습니다.</div>
          <div class="btn-row">
            <a class="btn" id="ghTokenLink" href="${GH_TOKEN_URL}" target="_blank" rel="noopener">🔑 토큰 발급 페이지 열기</a>
            <button class="mini-btn" id="ghTokenCopy">주소 복사</button>
          </div>
          <ol class="howto">
            <li>위 <b>토큰 발급 페이지</b>를 엽니다 — GitHub 에 로그인돼 있으면 바로 뜹니다.</li>
            <li><b>Note</b> 는 그대로, <b>Expiration</b> 은 <b>No expiration</b>, <b>Scopes</b> 는 <b>repo</b> 하나만 체크합니다.</li>
            <li>맨 아래 <b>Generate token</b> → 나온 <code>ghp_…</code> 를 복사해 위 칸에 붙여넣고 <b>[연결]</b>.</li>
          </ol>
          <label class="field">
            <span class="field-label">2) 저장소 (비워 두면 자동으로 만듭니다)</span>
            <input type="text" id="ghRepo" class="text-input" placeholder="ju78young/Diary-Sync" spellcheck="false">
          </label>
          <div class="field-note">‘소유자/저장소명’ 으로 적습니다. 없으면 <b>비공개</b> 저장소를 만들어 드리고, <b>공개 저장소에는 올리지 않습니다</b>.</div>
          <div class="btn-row">
            <button class="btn solid" id="ghSyncBtn">지금 동기화</button>
            <button class="btn" id="ghAutoBtn">자동 동기화 끄기</button>
            <button class="btn ghost" id="ghOffBtn">연결 해제</button>
          </div>
        </div>

        <div id="drivePanel" class="hidden">
          <div class="google-card" id="syncCard">
            <span class="gc-icon">☁️</span>
            <span class="gc-body">
              <span class="gc-title" id="syncState">연결 안 됨</span>
              <span class="gc-sub" id="syncEmail">${web ? '구글 계정으로 승인하면 아이패드·폰·PC가 같은 기록을 봅니다.' : '드라이브에 연결하면 폰과 PC가 같은 기록을 봅니다.'}</span>
            </span>
            <button class="btn solid gc-btn" id="syncConnect">연결</button>
          </div>
          <div class="gc-scopes" id="syncScopes">허용 권한 · ${SCOPE_SHORT} (앱이 만든 파일만)</div>
          ${web
            ? '<div class="field-note" id="syncWebHint">아이패드·웹은 구글 클라우드 콘솔에서 만든 <b>웹 애플리케이션</b> 클라이언트 ID가 필요합니다 — 아래 <b>고급 · 동기화 클라이언트 ID</b>에 넣고 <b>연결</b>을 누르면 구글 승인 화면이 열립니다.</div>'
            : '<div class="field-note hidden" id="syncSecretHint">⚠ 폰에서는 <b>보안 비밀(GOCSPX-…)</b>을 아래 고급 설정에 한 번 붙여넣어야 연결됩니다 (PC 패키지 config.json 참고).</div>'}
          <div class="btn-row">
            <button class="btn solid" id="syncNowBtn">지금 동기화</button>
            <button class="btn" id="syncAutoBtn">자동 동기화 끄기</button>
            <button class="btn ghost" id="syncOffBtn">연결 해제</button>
          </div>
          <div class="sync-gate hidden" id="syncFolderGate" role="alert">
            <div class="sg-head">🔗 기존 폰·PC 동기화 폴더를 찾지 못했습니다</div>
            <p class="sg-body">웹은 기본 권한(<b>앱이 만든 파일만</b>)으로는 다른 기기(폰·PC)가 만든
              <b>누룽지 다이어리 동기화</b> 폴더가 보이지 않습니다. 기존 기록과 이어 쓰려면 권한을
              <b>드라이브 전체 보기(drive)</b>로 바꾸고 다시 연결해 주세요. 지금 새 폴더를 만들면
              기록이 두 갈래로 나뉩니다.</p>
            <div class="btn-row">
              <button class="btn solid" id="syncScopeFix">권한을 '드라이브 전체 보기'로 바꾸고 다시 연결</button>
              <button class="btn ghost" id="syncNewFolder">처음부터 — 새 폴더 만들기</button>
            </div>
            <div class="field-note">기존 폴더가 정말 없거나 웹에서 새로 시작할 때만 새 폴더를 만드세요.</div>
          </div>
          <details class="adv" id="syncClientBox">
            <summary>고급 · 동기화 클라이언트 ID</summary>
            <p class="sect-desc">${web
              ? '아이패드·웹은 구글 클라우드 콘솔의 <b>웹 애플리케이션</b> 클라이언트를 써요. 아래 <b>승인된 리디렉션 URI</b>를 콘솔의 같은 칸에 그대로 넣어야 승인 뒤 다이어리로 돌아옵니다. 보안 비밀은 필요 없습니다.'
              : '폰과 PC가 <b>같은</b> 구글 OAuth 클라이언트(데스크톱 앱)를 써야 서로의 파일이 보입니다. 두 기기에 같은 값을 넣어 주세요.'}</p>
            <label class="field">
              <span class="field-label">OAuth 클라이언트 ID${web ? ' (웹 애플리케이션)' : ''}</span>
              <input type="text" id="syncClientId" class="text-input" placeholder="0000-xxxx.apps.googleusercontent.com" spellcheck="false">
            </label>
            ${web ? `
            <div class="field-note">승인된 리디렉션 URI · <code id="webRedirectUri">${webRedirectUri()}</code></div>
            <div class="btn-row"><button class="mini-btn" id="webRedirectCopy">승인 주소 복사</button></div>
            <label class="field">
              <span class="field-label">드라이브 권한</span>
              <select id="syncWebScope" class="text-input">
                <option value="file">앱이 만든 파일만 (drive.file)</option>
                <option value="full">드라이브 전체 보기 (기존 폰·PC 파일까지)</option>
              </select>
            </label>
            <div class="field-note">다른 기기에서 만든 동기화 파일이 보이지 않으면 <b>드라이브 전체 보기</b>로 바꾸고 다시 연결하세요. 권한을 바꿀 때에는 구글 승인 화면이 한 번 더 열립니다.</div>
            ` : `
            <label class="field" id="syncSecretField">
              <span class="field-label">클라이언트 보안 비밀 (선택)</span>
              <input type="password" id="syncClientSecret" class="text-input" placeholder="GOCSPX-..." spellcheck="false" autocomplete="off">
            </label>
            `}
            <div class="field-note" id="syncCfgNote">—</div>
          </details>
        </div>

        <div class="field-note" id="syncInfo">아직 동기화한 적 없음</div>
        <div class="btn-row">
          <button class="mini-btn" id="syncDiagBtn">🔎 동기화 진단</button>
        </div>
        <div class="field-note hidden" id="syncDiagOut"></div>
        <div class="btn-row pc-only-row">
          <button class="btn ghost" id="pcQuitBtn">⏻ 다이어리 끄기</button>
        </div>
      </section>`;
  }

  function toggleAuto() {
    settings.auto = !settings.auto;
    save(); paint();
    toast(settings.auto ? '자동 동기화를 켰습니다' : '자동 동기화를 껐습니다 · 지금 동기화로 직접 맞출 수 있어요');
  }

  function ensureCard() {
    if ($('#sectSync')) return;
    const body = $('#settingsModal .sheet-body');
    if (!body) return;
    const holder = document.createElement('div');
    holder.innerHTML = cardHtml();
    const card = holder.firstElementChild;
    const google = body.querySelector('.sect-google');
    if (google && google.nextSibling) body.insertBefore(card, google.nextSibling);
    else if (google) body.appendChild(card);
    else body.insertBefore(card, body.firstChild);

    /* ---- 방식 고르기 (v1.7.0) ---- */
    $$('#syncProviderSeg .seg-btn').forEach(b => b.addEventListener('click', () => setProvider(b.dataset.prov)));

    /* ---- GitHub ---- */
    const ghBtn = $('#ghConnectBtn');
    if (ghBtn) ghBtn.addEventListener('click', () => {
      if (isConnected() && settings.provider !== 'drive') { refreshStatus(true); toast('GitHub 연결됨 · ' + (settings.ghRepo || '')); return; }
      ghConnect();
    });
    const ghTok = $('#ghToken');
    if (ghTok) {
      ghTok.addEventListener('input', e => { settings.ghToken = e.target.value.trim(); save(); });
      ghTok.addEventListener('change', () => {
        settings.ghToken = ghTok.value.trim();
        settings.ghNeedsConnect = false;
        save(); paint();
      });
    }
    const ghRepoEl = $('#ghRepo');
    if (ghRepoEl) ghRepoEl.addEventListener('change', e => { settings.ghRepo = e.target.value.trim(); save(); paint(); });
    const ghCopy = $('#ghTokenCopy');
    if (ghCopy) ghCopy.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(GH_TOKEN_URL); toast('토큰 발급 주소를 복사했습니다', 3200); }
      catch (e) { toast('주소 · ' + GH_TOKEN_URL, 7000); }
    });
    const ghSyncBtnEl = $('#ghSyncBtn');
    if (ghSyncBtnEl) ghSyncBtnEl.addEventListener('click', () => {
      if (!isConnected()) { ghConnect(); return; }
      runSync({});
    });
    const ghAutoEl = $('#ghAutoBtn');
    if (ghAutoEl) ghAutoEl.addEventListener('click', toggleAuto);
    const ghOffEl = $('#ghOffBtn');
    if (ghOffEl) ghOffEl.addEventListener('click', () => {
      const ok = window.confirm('GitHub 동기화 연결을 해제할까요?\n토큰만 이 기기에서 지우고, 저장소에 있는 기록은 그대로 둡니다.');
      if (ok) ghDisconnect();
    });

    /* ---- 구글 드라이브 (기존) ---- */
    const cbtn = $('#syncConnect');
    if (cbtn) cbtn.addEventListener('click', () => {
      if (isConnected()) { refreshStatus(true); return; }
      connect();
    });
    const nowBtn = $('#syncNowBtn');
    if (nowBtn) nowBtn.addEventListener('click', () => {
      if (!isConnected()) { connect(); return; }
      runSync({});
    });
    const diagBtn = $('#syncDiagBtn');
    if (diagBtn) diagBtn.addEventListener('click', () => { diagnose(); });
    const autoBtn = $('#syncAutoBtn');
    if (autoBtn) autoBtn.addEventListener('click', toggleAuto);
    const quit = $('#pcQuitBtn');
    if (quit) {
      if (!IS_PC) { quit.parentElement.classList.add('hidden'); }
      else quit.addEventListener('click', async () => {
        if (!window.confirm('다이어리를 끌까요?\n기록은 이미 저장돼 있습니다 — 다시 열면 그대로 나옵니다.')) return;
        try { await fetch('/api/quit', { method: 'POST' }); } catch (e) { /* 무시 */ }
        document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;font-family:\'Malgun Gothic\',sans-serif;color:#6B6153;text-align:center;line-height:1.8">'
          + '<div><div style="font-size:40px">🌿</div><h2 style="font-size:18px;margin:10px 0">다이어리를 껐습니다</h2>'
          + '<p style="margin:0;font-size:13px">바탕화면의 <b>누룽지 다이어리</b> 아이콘으로 다시 열 수 있어요.</p></div></div>';
      });
    }
    const offBtn = $('#syncOffBtn');
    if (offBtn) offBtn.addEventListener('click', async () => {
      const ok = window.confirm('구글 동기화 연결을 해제할까요?\n기록과 사진은 이 기기에 그대로 남습니다.');
      if (ok) await disconnect();
    });
    // v1.5.4 — 기존 폰·PC 동기화 폴더를 못 찾았을 때의 두 갈래 길
    const scopeFix = $('#syncScopeFix');
    if (scopeFix) scopeFix.addEventListener('click', () => {
      settings.webScope = 'full';
      settings.folderGate = false;
      settings.lastError = '';
      WEB = { token: '', expiresAt: 0, email: WEB.email || '', scope: '', at: WEB.at || 0 };
      webSave();
      save();
      paint();
      toast("권한을 '드라이브 전체 보기'로 바꿉니다 — 구글 승인 화면에서 한 번 더 허용해 주세요", 4600);
      connect();
    });
    const newFolder = $('#syncNewFolder');
    if (newFolder) newFolder.addEventListener('click', async () => {
      const ok = window.confirm("기존 폰·PC 동기화 폴더와 따로 새 폴더를 만들까요?\n\n기존 기록이 있는 폴더와는 이어지지 않고, 이 웹의 기록만 새 폴더에 쌓입니다.");
      if (!ok) return;
      settings.folderGate = false;
      save();
      paint();
      try {
        await drive.createFolder();
        await runSync({});
      } catch (e) {
        toast('새 폴더를 만들지 못했습니다: ' + (e.message || e), 4400);
      }
    });
    // v1.5.3 — 클라이언트 ID 는 붙여넣는 즉시(input) 이 기기에 남긴다.
    const cidEl = $('#syncClientId');
    if (cidEl) {
      cidEl.addEventListener('input', e => { settings.clientId = e.target.value.trim(); save(); });
      cidEl.addEventListener('change', e => {
        settings.clientId = e.target.value.trim();
        save(); paint();
        if (IS_PC) pushPcConfig();
      });
    }
    const csecEl = $('#syncClientSecret');
    if (csecEl) csecEl.addEventListener('change', e => {
      settings.clientSecret = e.target.value.trim();
      save();
      if (IS_PC) pushPcConfig();
    });
    if (IS_WEB) {
      const scope = $('#syncWebScope');
      if (scope) {
        scope.value = settings.webScope === 'full' ? 'full' : 'file';
        scope.addEventListener('change', e => {
          settings.webScope = e.target.value === 'full' ? 'full' : 'file';
          settings.folderGate = false;
          save();
          // 권한이 바뀌면 이전 승인은 쓸 수 없다 — 다시 승인받는다
          if (WEB.token) {
            WEB = { token: '', expiresAt: 0, email: '', scope: '', at: WEB.at || 0 };
            webSave();
            settings.lastError = '';
            save();
            toast('권한을 바꿨습니다 — [연결]을 눌러 다시 승인해 주세요', 4200);
          }
          paint();
        });
      }
      const copy = $('#webRedirectCopy');
      if (copy) copy.addEventListener('click', async () => {
        const uri = webRedirectUri();
        try {
          await navigator.clipboard.writeText(uri);
          toast('승인 주소를 복사했습니다 · ' + uri, 4200);
        } catch (e) {
          toast('복사할 주소 · ' + uri, 6000);
        }
      });
    }
    if ((IS_PC || IS_WEB) && google) google.classList.add('android-only');
    // 아이패드·웹은 클라이언트 ID 를 넣어야 시작되므로 고급 칸을 처음부터 펼쳐 둔다
    if (IS_WEB && !cfg().clientId && $('#syncClientBox')) $('#syncClientBox').open = true;
    paint();
  }

  async function pushPcConfig() {
    try {
      await pcApi('/api/oauth/config', { clientId: cfg().clientId, clientSecret: cfg().clientSecret });
    } catch (e) { /* 무시 */ }
  }

  function paint() {
    const github = settings.provider !== 'drive';
    /* 방식 버튼 */
    $$('#syncProviderSeg .seg-btn').forEach(b => b.classList.toggle('on', b.dataset.prov === (github ? 'github' : 'drive')));
    const ghPanel = $('#ghPanel'), drPanel = $('#drivePanel');
    if (ghPanel) ghPanel.classList.toggle('hidden', !github);
    if (drPanel) drPanel.classList.toggle('hidden', github);

    const tag = $('#syncTag');
    if (tag) tag.textContent = settings.auto ? '자동' : '수동';

    /* ---- GitHub 카드 ---- */
    const ghCard = $('#ghCard');
    if (ghCard) {
      const on = !!settings.ghToken && !!settings.ghRepo && !!settings.ghLogin && !settings.ghNeedsConnect;
      ghCard.classList.toggle('on', on);
      ghCard.classList.toggle('expired', !!settings.ghNeedsConnect);
      const st = $('#ghState'), sub = $('#ghSub'), btn = $('#ghConnectBtn');
      if (st) st.textContent = on ? '연결됨' : (settings.ghNeedsConnect ? '토큰 다시 확인 필요' : '연결 안 됨');
      if (sub) {
        if (on) {
          const t = settings.ghLastSyncAt ? ' · 마지막 ' + fmtTime(settings.ghLastSyncAt) : '';
          const full = settings.ghRepo || '';
          const login = settings.ghLogin || '';
          /* 소유자가 나와 같으면 저장소 이름만 (폰 폭에서 잘리지 않게) */
          const short = (login && full.indexOf(login + '/') === 0) ? full.slice(login.length + 1) : full;
          sub.textContent = (login ? login + ' · ' : '') + short + t;
        } else if (settings.lastError && github) sub.textContent = settings.lastError;
        else sub.textContent = '토큰을 한 번 넣으면 계속 씁니다 (만료 없음)';
      }
      if (btn) btn.textContent = on ? '연결 확인' : (settings.ghNeedsConnect ? '다시 연결' : '연결');
      if (btn) btn.classList.toggle('warn', !!settings.ghNeedsConnect);
      const tok = $('#ghToken');
      if (tok && document.activeElement !== tok) tok.value = settings.ghToken || '';
      const rep = $('#ghRepo');
      if (rep && document.activeElement !== rep) rep.value = settings.ghRepo || '';
      const gAuto = $('#ghAutoBtn');
      if (gAuto) gAuto.textContent = settings.auto ? '자동 동기화 끄기' : '자동 동기화 켜기';
    }

    /* ---- 구글 드라이브 카드 ---- */
    const card = $('#syncCard');
    if (card) {
      const onDrive = settings.provider === 'drive' && isConnected();
      const expired = settings.provider === 'drive' && !!settings.needsReconnect;
      card.classList.toggle('on', onDrive);
      card.classList.toggle('expired', expired);
      const st = $('#syncState'), sub = $('#syncEmail'), btn = $('#syncConnect');
      const phoneErr = googlePhoneError();
      if (st) st.textContent = onDrive ? '연결됨' : (expired ? '연결 만료 · 다시 연결해 주세요' : '연결 안 됨');
      if (sub) {
        sub.textContent = onDrive
          ? (settings.email || '연결된 구글 계정')
          : (expired
            ? (settings.lastError || '구글 연결이 만료되었습니다 — [다시 연결]을 눌러 주세요')
            : (phoneErr
              ? phoneErr
              : (cfg().clientId
                ? (IS_WEB ? '구글 계정으로 승인하면 아이패드·폰·PC가 같은 기록을 봅니다.' : '구글 계정을 골라 승인하면 폰과 PC가 같은 기록을 봅니다.')
                : '아래 고급 설정에 동기화 클라이언트 ID를 넣어 주세요.')));
      }
      if (btn) btn.textContent = onDrive ? '연결 확인' : ((expired || phoneErr) ? '다시 연결' : (IS_WEB ? '연결 (구글 승인)' : '연결'));
      if (btn) btn.classList.toggle('warn', expired || !!phoneErr);
      const auto2 = $('#syncAutoBtn');
      if (auto2) auto2.textContent = settings.auto ? '자동 동기화 끄기' : '자동 동기화 켜기';
      const cid = $('#syncClientId'), csec = $('#syncClientSecret');
      if (cid && document.activeElement !== cid) cid.value = cfg().clientId || '';
      if (csec && document.activeElement !== csec) csec.value = cfg().clientSecret || '';
      const hint = $('#syncSecretHint');
      if (hint) hint.classList.toggle('hidden', !!cfg().clientSecret || IS_PC || IS_WEB);
      const note = $('#syncCfgNote');
      if (note) {
        const idTxt = cfg().clientId ? (cfg().clientId.length > 40 ? cfg().clientId.slice(0, 34) + '…' : cfg().clientId) : '';
        note.textContent = IS_WEB
          ? (idTxt ? '이 아이패드 클라이언트 ID · ' + idTxt : '아직 없음 — 웹 애플리케이션 클라이언트 ID를 넣어 주세요')
          : (idTxt ? '이 기기 클라이언트 ID · ' + idTxt : '아직 없음');
      }
      const gate = $('#syncFolderGate');
      if (gate) {
        const showGate = !!(IS_WEB && settings.folderGate && settings.provider === 'drive');
        gate.classList.toggle('hidden', !showGate);
        if (showGate) {
          const sel = $('#syncWebScope');
          if (sel) sel.value = settings.webScope === 'full' ? 'full' : 'file';
        }
      }
      const scopes = $('#syncScopes');
      if (scopes && IS_WEB) {
        scopes.textContent = settings.webScope === 'full'
          ? '허용 권한 · 드라이브 전체 보기 · 이메일 (폰·PC 파일까지 함께)'
          : '허용 권한 · 드라이브 파일 · 이메일 (앱이 만든 파일만)';
      }
    }
    /* 상태 줄 — 실패 이유를 방식과 상관없이 그대로 보여 준다 (v1.7.0) */
    if (settings.lastError) setStatus('동기화 실패 · ' + settings.lastError, 'warn');
  }

  /* 🔎 동기화 진단 (v1.5.9·v1.7.0) — 어디서 막히는지 단계별로 보여 준다.
     GitHub 는 토큰·계정·저장소·공개 여부, 구글은 토큰·폴더·파일을 본다.
     토큰 값 자체는 절대 찍지 않는다. */
  async function diagnose() {
    const out = $('#syncDiagOut');
    const lines = [];
    const put = s => {
      lines.push(s);
      if (out) { out.classList.remove('hidden'); out.textContent = lines.join('\n'); }
    };
    put('· 기기: ' + (IS_WEB ? '웹(아이패드·브라우저)' : IS_PC ? 'Windows PC' : '폰(안드로이드)'));
    put('· 방식: ' + (settings.provider !== 'drive' ? 'GitHub 비공개 저장소' : '구글 드라이브'));
    if (settings.provider !== 'drive') {
      put('· 토큰: ' + (settings.ghToken ? '있음' : '없음'));
      put('· 계정: ' + (settings.ghLogin || '확인 안 됨'));
      put('· 저장소: ' + (settings.ghRepo || '없음') + (settings.ghBranch ? ' · ' + settings.ghBranch : ''));
      if (!settings.ghToken) { put('→ GitHub 토큰을 넣고 [연결]을 눌러 주세요'); return lines.join('\n'); }
      try {
        const u = await ghUserInfo();
        put('· 토큰 확인: OK · ' + (u.login || ''));
        const parts = ghSplitRepo(settings.ghRepo);
        if (parts.owner && parts.repo) {
          const info = await ghRepoInfo(parts.owner, parts.repo);
          put('· 저장소: ' + (info ? (info.private ? '비공개 · 있음' : '⚠ 공개 · 있음(올릴 수 없음)') : '없음(연결하면 만듭니다)'));
          if (info) {
            const head = await ghHeadSha(parts.owner, parts.repo, info.default_branch || 'main');
            put('· 마지막 커밋: ' + (head ? head.slice(0, 7) : '없음'));
            const tree = head ? await ghTreeAt(parts.owner, parts.repo, head) : new Map();
            const syncF = tree.get(GH_SYNC_PATH);
            put('· 동기화 파일: ' + (syncF ? '있음' : '없음'));
            let photos = 0;
            tree.forEach((v, p) => { if (String(p).indexOf(GH_PHOTO_DIR + '/') === 0) photos++; });
            put('· 사진: ' + photos + '장');
          }
        } else {
          put('· 저장소: 아직 지정 안 됨 — 연결하면 비공개로 만듭니다');
        }
        const rl = await ghRequest('GET', '/rate_limit');
        if (rl.status === 200 && rl.json && rl.json.resources && rl.json.resources.core) {
          put('· 요청 한도: 남은 ' + rl.json.resources.core.remaining + '/' + rl.json.resources.core.limit);
        }
      } catch (e) { put('· GitHub 확인 실패: ' + (e.message || e)); }
      put('· 마지막 동기화: ' + (settings.ghLastSyncAt ? fmtTime(settings.ghLastSyncAt) : '없음'));
      if (settings.lastErrorDetail) put('· 마지막 오류: ' + settings.lastErrorDetail);
      put('→ 이 내용을 그대로 알려 주시면 원인을 바로 찾을 수 있습니다');
      return lines.join('\n');
    }
    const c = cfg();
    put('· 클라이언트 ID: ' + (c.clientId ? c.clientId.slice(0, 20) + '…' : '없음'));
    put('· 보안 비밀: ' + (c.clientSecret ? '있음' : '없음'));
    put('· 연결 상태: ' + (isConnected() ? '연결됨' : '연결 안 됨') + (settings.needsReconnect ? ' (다시 연결 필요)' : ''));
    if (!c.clientId) { put('→ 클라이언트 ID가 없어 동기화할 수 없습니다'); return lines.join('\n'); }
    if (!isConnected() && !IS_PC) { put('→ 위의 [다시 연결]을 먼저 눌러 주세요'); return lines.join('\n'); }
    try {
      const r = await http('GET', `${API}/oauth2/v3/userinfo`);
      if (isAuthExpired(r.status, r.body)) { authExpired(googleErrText(r.status, r.body)); put('→ 토큰이 만료되었습니다 — [다시 연결]을 눌러 주세요'); return lines.join('\n'); }
      const j = readJSON(r.body) || {};
      put('· 계정 확인: ' + (r.status === 200 ? ('OK · ' + (j.email || '이메일 없음')) : googleErrText(r.status, r.body)));
    } catch (e) { put('· 계정 확인 실패: ' + (e.message || e)); }
    try {
      const folderId = await drive.folder();
      put('· 동기화 폴더: ' + (folderId ? '찾음' : '없음'));
      if (folderId) {
        const files = await drive.listFolder(folderId);
        const f = files.find(x => x.name === SYNC_NAME);
        put('· 동기화 파일: ' + (f ? ('있음 · ' + (f.modifiedTime ? fmtTime(Date.parse(f.modifiedTime)) : '?')) : '없음'));
        put('· 사진: ' + files.filter(x => x.name && x.name.indexOf(PHOTO_PREFIX) === 0).length + '장');
      }
    } catch (e) { put('· 드라이브 확인 실패: ' + (e.message || e)); }
    put('· 마지막 동기화: ' + (settings.lastSyncAt ? fmtTime(settings.lastSyncAt) : '없음'));
    if (settings.lastErrorDetail) put('· 구글 오류: ' + settings.lastErrorDetail);
    put('→ 이 내용을 그대로 알려 주시면 원인을 바로 찾을 수 있습니다');
    return lines.join('\n');
  }

  async function refreshStatus(pullNow) {
    if (IS_PC) {
      const s = await pcApi('/api/oauth/status').catch(() => null);
      if (s) {
        window.__syncConnected = !!s.connected;
        if (s.email) settings.email = s.email;
        if (s.clientId && !settings.clientId) settings.clientId = s.clientId;
        /* PC 서버가 알려 준 실패 이유를 그대로 화면에 올린다 (v1.7.0)
           — 예전에는 연결만 끊고 이유를 숨서 '왜 또 만료?'가 됐다 */
        if (!s.connected && s.error) {
          settings.lastError = s.error;
          settings.lastErrorDetail = s.error;
          if (s.errorKind === 'client') settings.lastErrorKind = 'config';
          else if (s.errorKind === 'expired') { settings.lastErrorKind = 'auth'; settings.needsReconnect = true; }
          else settings.lastErrorKind = s.errorKind || '';
        }
        save();
      }
    }
    paint();
    if (pullNow && isConnected()) checkRemote();
  }

  /* ---------------- 자동 동기화 걸기 ---------------- */
  let debounceTimer = 0;
  function scheduleSync(why) {
    if (!settings.auto || !isConnected()) return;
    clearTimeout(debounceTimer);
    const wait = why === 'edit' ? DEBOUNCE_MS : 1200;
    debounceTimer = setTimeout(() => { runSync({ silent: true }); }, wait);
  }

  function watchEdits() {
    const bump = e => {
      const t = e.target;
      if (!t || !t.closest) return;
      if (t.closest('#settingsModal') || t.closest('.modal-backdrop')) return;   // 설정 창 조작은 무시
      if (t.closest('#views') || t.closest('.topbar')) scheduleSync('edit');
    };
    document.addEventListener('input', bump, true);
    document.addEventListener('change', bump, true);
    document.addEventListener('click', e => {
      const t = e.target;
      if (t && t.closest && (t.closest('#views') || t.closest('.topbar'))) scheduleSync('edit');
    }, true);
    window.addEventListener('focus', () => {
      if (document.visibilityState !== 'visible') return;
      if (!settings.auto || !isConnected()) return;
      if (Date.now() - lastCheck < FOCUS_GAP_MS) return;
      checkRemote();
    });
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible' && settings.auto && isConnected() && Date.now() - lastCheck > FOCUS_GAP_MS) checkRemote();
    });
    setInterval(() => {
      if (!settings.auto || !isConnected() || document.visibilityState !== 'visible') return;
      if (Date.now() - lastCheck < IDLE_POLL_MS) return;
      // 1) 이 기기 기록이 바뀌었는지 먼저 본다 (놓친 수정도 잡는다)
      localSig().then(sig => {
        if (sig !== settings.sig) { lastCheck = Date.now(); runSync({ silent: true }); return; }
        // 2) 드라이브 쪽이 바뀌었는지
        checkRemote();
      });
    }, IDLE_POLL_MS);
  }

  /** 이 기기 기록의 지문 — updatedAt 이 가장 큰 값과 개수만 본다 */
  async function localSig() {
    try {
      const [days, months, memos] = await Promise.all([storeAll('days'), storeAll('months'), storeAll('memos')]);
      let mx = 0;
      days.forEach(d => { mx = Math.max(mx, Number(d.updatedAt) || 0); });
      months.forEach(m => { mx = Math.max(mx, Number(m.updatedAt) || 0); });
      memos.forEach(m => { mx = Math.max(mx, Number(m.updatedAt) || 0); });
      return `${days.length}/${months.length}/${memos.length}/${mx}`;
    } catch (e) { return ''; }
  }

  /* ---------------- PC 폴더 자동 저장 (로컬 JSON 사본) ---------------- */
  let localSaveAt = 0, localDirty = false;
  async function pcLocalBackup(reason) {
    if (!IS_PC) return;
    if (Date.now() - localSaveAt < 5 * 60000 && reason !== 'manual') return;
    try {
      const days = await storeAll('days');
      const photos = await storeAll('photos');
      if (photos.length > 400 && reason !== 'manual') return;      // 너무 크면 손으로만
      const out = [];
      for (const d of days) {
        const rec = dayRecord(d);
        rec.photos = [];
        for (const p of (d.photos || [])) {
          const pr = await storeGet('photos', p.id);
          if (!pr || !pr.blob) continue;
          rec.photos.push(Object.assign({}, photoMeta(p), { dataUrl: await blobToDataUrl(pr.blob) }));
        }
        if (d.account) {
          rec.account.photos = [];
          for (const p of ((d.account || {}).photos || [])) {
            const pr = await storeGet('photos', p.id);
            if (!pr || !pr.blob) continue;
            rec.account.photos.push({ id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0, dataUrl: await blobToDataUrl(pr.blob) });
          }
        }
        out.push(rec);
      }
      const months = [];
      for (const m of await storeAll('months')) {
        const rec = monthRecord(m);
        months.push(rec);
      }
      const memos = [];
      for (const m of await storeAll('memos')) {
        const rec = memoRecord(m);
        for (const it of rec.items) {
          if (it.photoId) {
            const pr = await storeGet('photos', it.photoId);
            if (pr && pr.blob) it.photo = { id: it.photoId, w: pr.w || 0, h: pr.h || 0, ts: pr.ts || 0, dataUrl: await blobToDataUrl(pr.blob) };
          }
        }
        memos.push(rec);
      }
      const payload = {
        app: 'nurungji-weekly-diary', version: 3, appVersion: VERSION,
        exportedAt: nowIso(), days: out, months, memos
      };
      const res = await pcFetch('/api/local/backup', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ days: out.length, photos: photos.length, json: JSON.stringify(payload) })
      }, 30000);
      if (res.ok) { localSaveAt = Date.now(); localDirty = false; }
    } catch (e) { /* 다음에 다시 */ }
  }

  async function restoreFromPcBackupIfEmpty() {
    if (!IS_PC) return false;
    try {
      const days = await storeAll('days');
      if (days.length) return false;
      const r = await pcFetch('/api/local/backup', { method: 'GET' }, 20000);
      const j = await r.json();
      if (!j || !j.json) return false;
      const obj = readJSON(j.json);
      if (!obj || !Array.isArray(obj.days) || !obj.days.length) return false;
      if (window.NurungjiTest && window.NurungjiTest.applyBackup) {
        await window.NurungjiTest.applyBackup(obj, 'merge');
        toast(`이 PC에 저장돼 있던 기록 ${obj.days.length}일을 되살렸습니다`, 4500);
        refreshViews();
        return true;
      }
    } catch (e) { /* 무시 */ }
    return false;
  }

  /* ---------------- 웹(PWA) 새 버전 — skipWaiting + 새로고침 배너 (v1.5.4) ----------------
     sw.js 가 새 껍데기를 받아 두면(install) 기다리지 않고 바로 활성화되고(skipWaiting),
     이 페이지를 넘겨받는다(clients.claim). 그러면 여기서 '새 버전이 준비되었습니다 · 새로고침'
     배너를 띄워, 아이패드 홈 화면 앱을 껐다 켜지 않아도 새 버전으로 넘어가게 한다. */
  let swReg = null, swReloading = false, swBanner = null, swLastCheck = 0;

  function showSwBanner() {
    if (!document.body) return;
    if (swBanner && swBanner.isConnected) return;
    hideSwBanner();
    swBanner = document.createElement('div');
    swBanner.className = 'sw-update';
    swBanner.setAttribute('role', 'status');
    swBanner.innerHTML = '<span class="swu-text">새 버전이 준비되었습니다</span>' +
      '<button type="button" class="swu-btn">새로고침</button>';
    const btn = swBanner.querySelector('.swu-btn');
    if (btn) btn.addEventListener('click', activateNewVersion);
    document.body.appendChild(swBanner);
  }
  function hideSwBanner() {
    if (swBanner && swBanner.parentNode) swBanner.parentNode.removeChild(swBanner);
    swBanner = null;
  }
  /** 새 워커에게 '기다리지 말고 활성화'를 보내고 새로고침한다 (보내지 못해도 새로고침은 한다) */
  function activateNewVersion() {
    try { if (swReg && swReg.waiting) swReg.waiting.postMessage('SKIP_WAITING'); } catch (e) { /* 무시 */ }
    swReloading = true;
    hideSwBanner();
    setTimeout(() => { try { location.reload(); } catch (e) { /* 무시 */ } }, 700);
  }
  function watchServiceWorker(reg) {
    swReg = reg;
    if (!reg || !('addEventListener' in reg)) return;
    const check = () => { if (reg.waiting && navigator.serviceWorker.controller) showSwBanner(); };
    check();
    reg.addEventListener('updatefound', () => {
      const w = reg.installing;
      if (!w) return;
      w.addEventListener('statechange', () => {
        // 새 워커가 준비됨 — 이미 이 페이지를 굴리고 있는 워커가 있으면(=업데이트) 배너를 띄운다
        if (w.state === 'installed' && navigator.serviceWorker.controller) showSwBanner();
      });
    });
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (swReloading) { try { location.reload(); } catch (e) { /* 무시 */ } }
    });
    // 홈 화면 앱은 다시 열어도 새로고침이 없을 수 있어, 보일 때마다(10분에 한 번) 새 버전을 확인한다
    const tick = () => {
      if (!reg || document.visibilityState !== 'visible') return;
      if (Date.now() - swLastCheck < 10 * 60 * 1000) return;
      swLastCheck = Date.now();
      try { reg.update().catch(() => { /* 오프라인 등 */ }); } catch (e) { /* 무시 */ }
    };
    document.addEventListener('visibilitychange', tick);
    setInterval(tick, 5 * 60 * 1000);
  }
  function setupServiceWorker() {
    if (!('serviceWorker' in navigator) || !/^https?:$/.test(location.protocol)) return;
    navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' })
      .then(reg => watchServiceWorker(reg))
      .catch(() => { /* 파일로 열었거나 시크릿 모드 — 인터넷이 되면 그때 된다 */ });
  }

  /* ---------------- 시작 ---------------- */
  async function boot() {
    wrapBridge();
    // 저장소가 아직 안 열렸으면 잠깐 기다린다 (앱이 먼저 DB 를 연다)
    for (let i = 0; i < 20; i++) {
      try { await storeAll('days'); break; } catch (e) { await sleep(400); }
    }
    if (IS_PC) {
      const info = await pcFetch('/api/info', { method: 'GET' }, 15000).then(r => r.json()).catch(() => null);
      if (info) {
        if (info.clientId) { settings.clientId = settings.clientId || info.clientId; }
        if (info.deviceName) settings.deviceName = info.deviceName;
        if (info.clientSecret && !settings.clientSecret) settings.clientSecret = info.clientSecret;
        if (info.connected) window.__syncConnected = true;
        if (info.email) settings.email = info.email;
        if (info.clientId || info.clientSecret) save();
      }
      document.body.classList.add('pc-mode');
      await restoreFromPcBackupIfEmpty();
    }
    if (IS_WEB) {
      document.body.classList.add('web-mode');
      // 홈 화면에 추가한 뒤에도 열리도록 앱 껍데기를 미리 받아 두고, 새 버전이 오면 배너로 알린다
      setupServiceWorker();
    }
    ensureCard();
    paint();
    watchEdits();
    // 설정을 열 때마다 상태 갱신
    const btn = $('#settingsBtn');
    if (btn) btn.addEventListener('click', () => setTimeout(() => { ensureCard(); refreshStatus(false); }, 120));
    const openers = ['#backupBtn'];
    openers.forEach(sel => { const b = $(sel); if (b) b.addEventListener('click', () => setTimeout(() => { ensureCard(); refreshStatus(false); }, 120)); });

    // 구글 승인 화면에서 돌아온 경우 — 주소의 #access_token 을 보관하고 바로 맞춘다
    if (IS_WEB) {
      try { await handleWebReturn(); } catch (e) { /* 승인 처리 실패는 아래 자동 동기화가 다시 시도한다 */ }
      // 1시간 승인이 조용히 끝났을 때도 화면에 바로 알린다
      setInterval(() => {
        if (!WEB.token || webToken()) return;
        WEB = { token: '', expiresAt: 0, email: WEB.email || '', scope: '', at: WEB.at || 0 };
        webSave();
        settings.lastError = '구글 승인이 만료되었습니다 (1시간) — [연결]을 눌러 다시 승인해 주세요';
        save();
        paint();
      }, 60000);
    }

    if (IS_PC) {
      // 앱 정보 줄을 'Windows PC' 로
      const mark = () => { const el = $('#appInfo'); if (el && el.textContent.indexOf('Windows PC') < 0) el.textContent = el.textContent.replace(/웹 미리보기|Android 앱/, 'Windows PC').replace(/버전 [\d.]+/, '버전 ' + VERSION); };
      mark(); setInterval(mark, 3000);
      setInterval(() => pcLocalBackup('auto'), 60000);
    }

    await sleep(2500);
    if (settings.auto && isConnected()) runSync({ silent: true });
  }

  window.NurungjiSync = {
    version: VERSION,
    // 개인용 빌드에 박아 둔 구글 보안 비밀 — 업데이트 전에 설정에 옮겨 두는 데만 쓴다 (v1.5.5)
    baked: () => (BAKED.clientSecret ? { clientId: BAKED.clientId, clientSecret: BAKED.clientSecret } : null),
    platform: IS_WEB ? 'web' : (IS_PC ? 'pc' : 'android'),
    sync: opts => runSync(opts || {}),
    check: checkRemote,
    connect,
    disconnect,
    settings: () => settings,
    setClient: (id, secret) => { settings.clientId = id || ''; if (secret !== undefined) settings.clientSecret = secret || ''; save(); paint(); if (IS_PC) pushPcConfig(); },
    localBackup: () => pcLocalBackup('manual'),
    isConnected,
    /* v1.7.0 — 방식 고르기와 GitHub 동기화 */
    provider: () => settings.provider,
    setProvider,
    gh: {
      connect: ghConnect,
      disconnect: ghDisconnect,
      request: ghRequest,
      user: ghUserInfo,
      repoInfo: ghRepoInfo,
      head: () => ghHeadSha(ghSplitRepo(settings.ghRepo).owner, ghSplitRepo(settings.ghRepo).repo, settings.ghBranch || 'main'),
      splitRepo: ghSplitRepo,
      tokenUrl: GH_TOKEN_URL
    },
    // 미리보기·점검용 (v1.5.4) — 새 버전 배너
    sw: {
      bannerVisible: () => !!swBanner,
      showBanner: () => showSwBanner(),
      hideBanner: () => hideSwBanner(),
      activate: () => activateNewVersion(),
      watch: reg => watchServiceWorker(reg)
    },
    web: {
      redirectUri: webRedirectUri,
      scopes: webScopes,
      authUrl: webAuthUrl,
      token: webToken,
      expiresAt: () => Number(WEB.expiresAt || 0),
      email: () => WEB.email || '',
      handleReturn: handleWebReturn
    },
    _debug: {
      buildLocal, mergeKind, drive, http, uploadFile, applyRemote,
      errInfo, isAuthExpired, httpFailed, explainGoogle, noteBlocked,
      pullPhotosVia, pushPhotosVia, driveAdapter, githubAdapter, ghRequest, ghCreateCommit
    }
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
