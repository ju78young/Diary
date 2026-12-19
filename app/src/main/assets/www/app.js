'use strict';
/* ============================================================
   누룽지 위클리 다이어리 · app.js
   - 일간 / 주간 / 월간 보기, IndexedDB 로컬 저장 (기록·일정·사진·식단·기분·약)
   - JSON 백업/복원, Google 드라이브 백업, Google 캘린더 동기화, .ics 가져오기
   - PDF 저장(안드로이드 PrintManager / 브라우저 인쇄)
   ============================================================ */
(function () {
  /* 앱 버전 — 안드로이드 앱에서는 네이티브가 build.gradle.kts 의 versionName 을 그대로 넘겨 준다.
     웹 미리보기에서는 아래 값(릴리스마다 갱신)을 쓴다. 설정 화면·백업에 모두 이 값이 쓰인다. */
  const APP_VERSION = (function () {
    try {
      const b = window.NurungjiBridge;
      const v = (b && typeof b.appVersion === 'function') ? String(b.appVersion() || '') : '';
      return v || '1.7.8';
    } catch (e) { return '1.7.8'; }
  })();
  const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토'];
  const WEATHERS = [
    { k: 'sunny', e: '☀️', label: '맑음' },
    { k: 'cloud', e: '⛅', label: '구름' },
    { k: 'overcast', e: '☁️', label: '흐림' },
    { k: 'rain', e: '🌧️', label: '비' },
    { k: 'snow', e: '❄️', label: '눈' },
    { k: 'wind', e: '💨', label: '바람' }
  ];
  // v1.4.0 — 주간 종이·PDF 근무현황 배지는 4글자까지 그대로 보인다 (오전근무·오후근무·휴일근무·오후반차)
  const SHIFTS = {
    morning: { label: '오전근무조', short: '오전근무', cls: 'morning' },
    afternoon: { label: '오후근무조', short: '오후근무', cls: 'afternoon' },
    holiday: { label: '휴일근무', short: '휴일근무', cls: 'holiday' },
    vacation: { label: '휴가', short: '휴가', cls: 'vacation' },
    halfpm: { label: '오후반차', short: '오후반차', cls: 'halfpm' },
    off: { label: '휴무', short: '휴무', cls: 'off' },
    // 예전 기록에만 남는 값 — v1.2.3 에서 선택 버튼에서 뺐다(야간·병가). 저장된 날은 그대로 보인다.
    night: { label: '야간', short: '야간', cls: 'night' },
    sick: { label: '병가', short: '병가', cls: 'sick' }
  };
  // 일간 근무현황 선택 버튼 — 이 순서로 보인다 (v1.2.3: 휴일근무·오후반차 추가, 야간·병가 삭제)
  const SHIFT_CHOICES = ['morning', 'afternoon', 'holiday', 'vacation', 'halfpm', 'off'];
  // 화면에는 점심·저녁 2칸만 보여 준다(v1.1.7 — 아침은 늘 비슷해 뺐다).
  // 'breakfast'·'snack'은 예전 백업과의 호환을 위해 데이터에만 남긴다.
  const MEALS = [['lunch', '점심', 'l'], ['dinner', '저녁', 'd']];
  const MEAL_KEYS = ['breakfast', 'lunch', 'dinner', 'snack'];
  // 상단 기분·상태 이모티콘 — 날짜 칸 머리에 근무현황·날씨와 나란히 표시된다
  // v1.3.6 — 여러 개를 한꺼번에 고를 수 있다(day.moods 배열, day.mood 는 첫 번째 값의 예전 호환).
  //   40~50대 일상에 맞춰 유아틱한 표정은 덜고(🥰→😄, 🤯→😣, 😢→😔) 뜨밤·한잔·나들이·산책·경사를 더했다.
  const MOODS = [
    { k: '', e: '—', label: '없음' },
    { k: 'good', e: '😊', label: '좋음' },
    { k: 'happy', e: '😄', label: '기쁨' },
    { k: 'calm', e: '😌', label: '평온' },
    { k: 'steamy', e: '❤️‍🔥', label: '뜨밤' },
    { k: 'drink', e: '🍺', label: '한잔' },
    { k: 'coffee', e: '☕', label: '여유' },
    { k: 'drive', e: '🚗', label: '나들이' },
    { k: 'walk', e: '🚶', label: '산책' },
    { k: 'workout', e: '💪', label: '운동' },
    { k: 'tired', e: '😴', label: '피곤' },
    { k: 'fire', e: '🔥', label: '열일' },
    { k: 'angry', e: '😤', label: '스트레스' },
    { k: 'busy', e: '😣', label: '바쁨' },
    { k: 'sick', e: '🤒', label: '아픔' },
    { k: 'party', e: '🎉', label: '경사' },
    { k: 'music', e: '🎵', label: '음악' },
    { k: 'sad', e: '😔', label: '아쉬움' }
  ];
  /** 실제로 고를 수 있는 기분 키(빈 값 제외) */
  const MOOD_KEYS = new Set(MOODS.map(m => m.k).filter(Boolean));
  /** 예전 기록(day.mood 문자열)도 잃지 않고 배열로 읽어 준다 */
  function moodKeysOf(day) {
    if (!day) return [];
    const arr = Array.isArray(day.moods) ? day.moods.filter(k => MOOD_KEYS.has(k)) : [];
    if (arr.length) return arr.filter((k, i) => arr.indexOf(k) === i);
    return (typeof day.mood === 'string' && MOOD_KEYS.has(day.mood)) ? [day.mood] : [];
  }
  function moodOpts(day) {
    return moodKeysOf(day).map(k => MOODS.find(m => m.k === k)).filter(Boolean);
  }
  /** 첫 번째 기분 — 예전 코드(검색·요약)와의 호환 */
  function moodOpt(day) {
    return moodOpts(day)[0] || null;
  }
  /** 고른 기분을 저장한다 — 배열과 예전 문자열을 함께 맞춰 둔다(예전 버전·백업 호환) */
  function setMoods(day, keys) {
    const list = (keys || []).filter(k => MOOD_KEYS.has(k));
    day.moods = list;
    day.mood = list[0] || '';
  }
  /** 여러 기분을 한 줄로 — 칸이 좁으면 max 개까지만 보이고 나머지는 +n */
  function moodEmojis(day, max) {
    const list = moodOpts(day);
    if (!list.length) return '';
    const shown = list.slice(0, max);
    const rest = list.length - shown.length;
    return esc(shown.map(m => m.e).join('')) + (rest > 0 ? `<span class="mood-more">+${rest}</span>` : '');
  }
  function moodTitle(day) {
    return moodOpts(day).map(m => m.label).join(' · ');
  }
  const MED_LEGACY_KEYS = ['morning', 'lunch', 'evening'];
  const SCOPE_CAL = 'https://www.googleapis.com/auth/calendar.readonly';
  const SCOPE_DRIVE = 'https://www.googleapis.com/auth/drive.file';
  const SCOPE_DRIVE_READ = 'https://www.googleapis.com/auth/drive.readonly';
  const SCOPE_EMAIL = 'https://www.googleapis.com/auth/userinfo.email';
  /** 앱(안드로이드 네이티브)에서 연결한 구글 계정을 가리키는 예약어 — 네이티브 브리지의 NATIVE_KEY 와 같아야 한다 */
  const NATIVE_KEY = 'native';
  /** 원터치 연결 때 요청하는 권한 (오픈아이디·이메일은 계정 표시용) */
  const NATIVE_SCOPES = ['openid', SCOPE_EMAIL, SCOPE_CAL, SCOPE_DRIVE];
  const BACKUP_NAME = '누룽지_위클리다이어리_백업.json';

  /* 국내 공휴일·휴장일 (설날·추석·부처님오신날은 음력이라 연도별로 표에 적었다)
     ※ 사용자 구글 캘린더에 들어온 '휴일·공휴일' 일정도 같이 본다. */
  const HOLIDAYS = {
    '2026-01-01': '신정',
    '2026-02-16': '설날 연휴', '2026-02-17': '설날', '2026-02-18': '설날 연휴',
    '2026-03-01': '삼일절', '2026-03-02': '삼일절 대체공휴일',
    '2026-05-01': '노동절', '2026-05-05': '어린이날',
    '2026-05-24': '부처님오신날', '2026-05-25': '부처님오신날 대체공휴일',
    '2026-06-06': '현충일', '2026-07-17': '제헌절',
    '2026-08-15': '광복절', '2026-08-17': '광복절 대체공휴일',
    '2026-09-24': '추석 연휴', '2026-09-25': '추석', '2026-09-26': '추석 연휴',
    '2026-10-03': '개천절', '2026-10-05': '개천절 대체공휴일',
    '2026-10-09': '한글날', '2026-12-25': '성탄절', '2026-12-31': '연말 휴장',
    '2027-01-01': '신정',
    '2027-02-06': '설날 연휴', '2027-02-07': '설날', '2027-02-08': '설날 연휴',
    '2027-02-09': '설날 대체공휴일',
    '2027-03-01': '삼일절',
    '2027-05-01': '노동절', '2027-05-03': '노동절 대체공휴일',
    '2027-05-05': '어린이날', '2027-05-13': '부처님오신날',
    '2027-06-06': '현충일',
    '2027-07-17': '제헌절', '2027-07-19': '제헌절 대체공휴일',
    '2027-08-15': '광복절', '2027-08-16': '광복절 대체공휴일',
    '2027-09-14': '추석 연휴', '2027-09-15': '추석', '2027-09-16': '추석 연휴',
    '2027-10-03': '개천절', '2027-10-04': '개천절 대체공휴일',
    '2027-10-09': '한글날', '2027-10-11': '한글날 대체공휴일',
    '2027-12-25': '성탄절', '2027-12-27': '성탄절 대체공휴일', '2027-12-31': '연말 휴장'
  };
  const HOLIDAY_RE = /공휴일|휴일|신정|설날|삼일절|3[·.]\s?1절|어린이날|부처님|석가탄신일|현충일|광복절|개천절|한글날|성탄절|크리스마스|추석|대체공휴일|근로자의\s?날|노동절|제헌절|휴장/;
  function holidayNameOf(dateStr, day) {
    if (HOLIDAYS[dateStr]) return HOLIDAYS[dateStr];
    for (const s of ((day && day.schedules) || [])) {
      if (s && s.title && HOLIDAY_RE.test(s.title)) return String(s.title).trim();
    }
    return null;
  }
  function marketState(dateStr, day) {
    const d = parseYmd(dateStr);
    const wd = d.getDay();
    if (wd === 0) return { open: false, reason: '일요일 휴장' };
    if (wd === 6) return { open: false, reason: '토요일 휴장' };
    const h = holidayNameOf(dateStr, day);
    if (h) return { open: false, reason: h };
    return { open: true, reason: '장 열리는 날' };
  }

  /* ---------------- 유틸 ---------------- */
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const pad = n => String(n).padStart(2, '0');
  const ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const parseYmd = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
  const addDays = (d, n) => { const x = new Date(d.getTime()); x.setDate(x.getDate() + n); return x; };
  const startOfWeek = d => { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); const w = x.getDay(); return addDays(x, w === 0 ? -6 : 1 - w); };
  /** v1.4.1 — 다이어리 보기·목록 보기가 함께 쓰는 ‘일~토’ 주의 첫날(일요일).
      state.weekStart 는 월요일이라 하루 물러나 쓴다. 두 화면의 날짜 범위가 어깨나지 않게 한 곳에서만 정한다. */
  const weekFirstDay = weekStart => addDays(weekStart, -1);
  /** 어떤 날짜가 속한 일~토 주의 월요일 — 일요일은 그 주의 첫날이라 다음 월요일이 기준이다 */
  const weekStartOfDate = d => startOfWeek(addDays(d, 1));
  const firstOfMonth = d => new Date(d.getFullYear(), d.getMonth(), 1);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const todayStr = () => ymd(new Date());
  /** 주차 — 다이어리 종이·월 색인(1~12)과 같은 규칙으로 센다: 일~토 주, 그 주 목요일이 속한 달의 N번째 주.
      monday 는 state.weekStart(월요일) 그대로 받는다 — 목요일은 월요일 + 3일. */
  function weekLabelParts(monday) {
    const thu = addDays(monday, 3);
    return { year: thu.getFullYear(), month: thu.getMonth() + 1, nth: Math.ceil(thu.getDate() / 7) };
  }
  function weekTitleOf(monday) {
    const p = weekLabelParts(monday);
    return `${p.year}년 ${p.month}월 ${p.nth}주차`;
  }
  function rangeLabel(monday) {
    const sun = addDays(monday, 6);
    const mm = m => `${m.getMonth() + 1}.${m.getDate()}`;
    if (monday.getMonth() === sun.getMonth()) return `${mm(monday)} – ${sun.getDate()}`;
    return `${mm(monday)} – ${mm(sun)}`;
  }
  function toast(msg, ms) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add('hidden'), ms || 2400);
  }
  function busy(on, text) {
    const el = $('#busy');
    if (on) { $('#busyText').textContent = text || '처리 중…'; el.classList.remove('hidden'); }
    else el.classList.add('hidden');
  }
  function confirmDialog(title, body) {
    return new Promise(resolve => {
      $('#confirmTitle').textContent = title;
      $('#confirmBody').textContent = body;
      const m = $('#confirmModal');
      m.classList.remove('hidden');
      const done = v => {
        m.classList.add('hidden');
        $('#confirmOk').onclick = null;
        $('#confirmCancel').onclick = null;
        resolve(v);
      };
      $('#confirmOk').onclick = () => done(true);
      $('#confirmCancel').onclick = () => done(false);
    });
  }
  function readJSON(s) { try { return JSON.parse(s); } catch (e) { return null; } }


  /* ---------------- ☁️ 날씨 가져오기 (Open-Meteo · 무료) ----------------
     지금 보고 있는 날짜의 날씨 아이콘과 최저/최고 기온을 채운다.
     채운 뒤에도 날씨 버튼·기온 칸은 그대로 손으로 고칠 수 있다.
     (v1.3.9) 공개 소스에는 사는 곳을 넣지 않는다 — 기본값은 서울.
     (v1.5.7) 이제 사는 곳을 코드에 박지 않고, 설정에서 지역을 골라 저장한다.
        · 저장 위치: localStorage 설정(weatherPlace) — 기기마다 한 번만 고르면 된다
        · 지역명 검색(Open-Meteo Geocoding) + 주요 도시 빠른 선택 + 현재 위치
        · 저장된 이름·좌표로 그 날짜의 날씨를 받고, 안내 문구에도 그 지역 이름이 나온다 */
  const WEATHER_DEFAULT = { name: '서울', lat: 37.5665, lon: 126.978 };
  const WEATHER_PLACE = WEATHER_DEFAULT.name, WEATHER_LAT = WEATHER_DEFAULT.lat, WEATHER_LON = WEATHER_DEFAULT.lon;
  /* 빠른 선택 — 시·도 청사 소재지와 큰 도시. 검색(Open-Meteo)이 한국 지명을 잘 못 찾을 때
     한 번에 고를 수 있게 둔다. 좌표는 소수 넷째 자리까지(약 10m)면 날씨에 충분하다. */
  const WEATHER_PRESETS = [
    { name: '서울', lat: 37.5665, lon: 126.9780 },
    { name: '부산', lat: 35.1796, lon: 129.0756 },
    { name: '대구', lat: 35.8714, lon: 128.6014 },
    { name: '인천', lat: 37.4563, lon: 126.7052 },
    { name: '광주', lat: 35.1595, lon: 126.8526 },
    { name: '대전', lat: 36.3504, lon: 127.3845 },
    { name: '울산', lat: 35.5384, lon: 129.3114 },
    { name: '세종', lat: 36.4800, lon: 127.2890 },
    { name: '수원', lat: 37.2636, lon: 127.0286 },
    { name: '춘천', lat: 37.8813, lon: 127.7300 },
    { name: '청주', lat: 36.6424, lon: 127.4890 },
    { name: '전주', lat: 35.8242, lon: 127.1480 },
    { name: '창원', lat: 35.2280, lon: 128.6811 },
    { name: '포항', lat: 36.0190, lon: 129.3435 },
    { name: '강릉', lat: 37.7519, lon: 128.8761 },
    { name: '제주', lat: 33.4996, lon: 126.5312 },
    { name: '서귀포', lat: 33.2541, lon: 126.5601 }
  ];
  /** 지금 쓰는 날씨 지역 — 설정에 저장된 값이 있으면 그것, 없으면 기본값(서울) */
  function weatherPlace() {
    const w = settings && settings.weatherPlace;
    if (w && typeof w === 'object' && w.name && Number.isFinite(Number(w.lat)) && Number.isFinite(Number(w.lon))) {
      return { name: String(w.name).slice(0, 30), lat: Number(w.lat), lon: Number(w.lon) };
    }
    return { name: WEATHER_PLACE, lat: WEATHER_LAT, lon: WEATHER_LON };
  }
  /** 받침에 따라 ‘로/으로’ — 지역 이름 뒤에 붙인다 */
  function josaRo(word) {
    const c = String(word == null ? '' : word).trim().slice(-1);
    const code = c ? c.charCodeAt(0) : 0;
    if (code < 0xac00 || code > 0xd7a3) return '로';
    return ((code - 0xac00) % 28 !== 0) ? '으로' : '로';
  }
  function setWeatherPlace(place, opts) {
    const p = place && place.name && Number.isFinite(Number(place.lat)) && Number.isFinite(Number(place.lon))
      ? { name: String(place.name).slice(0, 30), lat: Number(place.lat), lon: Number(place.lon) }
      : null;
    if (!p) return false;
    settings.weatherPlace = p;
    saveSettings();
    paintWeatherPlace();
    if (!(opts && opts.silent)) toast(`날씨 지역을 ‘${p.name}’${josaRo(p.name)} 바꿨습니다`, 2800);
    return true;
  }
  /** 날씨 카드·설정 칸에 지금 지역 이름을 보여 준다 */
  function paintWeatherPlace() {
    const p = weatherPlace();
    const btn = $('#weatherPlaceBtn');
    if (btn) {
      btn.textContent = '📍 ' + p.name;
      btn.title = `날씨 지역: ${p.name} (${p.lat.toFixed(3)}, ${p.lon.toFixed(3)}) — 눌러서 바꿉니다`;
    }
    const cur = $('#wpCurrent');
    if (cur) cur.textContent = `${p.name} · 위도 ${p.lat.toFixed(3)} · 경도 ${p.lon.toFixed(3)}`;
    const note = $('#weatherPlaceNote');
    if (note) note.textContent = `지금은 ‘${p.name}’ 날씨를 받습니다 · 기기마다 한 번만 고르면 됩니다`;
  }
  const WMO_KEY = {
    0: 'sunny', 1: 'cloud', 2: 'cloud', 3: 'overcast', 45: 'overcast', 48: 'overcast',
    51: 'rain', 53: 'rain', 55: 'rain', 56: 'rain', 57: 'rain',
    61: 'rain', 63: 'rain', 65: 'rain', 66: 'rain', 67: 'rain',
    71: 'snow', 73: 'snow', 75: 'snow', 77: 'snow',
    80: 'rain', 81: 'rain', 82: 'rain', 85: 'snow', 86: 'snow',
    95: 'rain', 96: 'rain', 99: 'rain'
  };
  function weatherKeyOf(code) { return WMO_KEY[Number(code)] || null; }
  /** 인터넷에서 글자 받기 — 폰은 네이티브 브리지, PC 는 로컬 서버 대행, 웹은 fetch */
  async function getText(url) {
    const r = await netRequest('', 'GET', url, {});
    return { status: r.status, text: r.body || '' };
  }
  async function fillWeatherForDay(day) {
    if (!day || !/^\d{4}-\d{2}-\d{2}$/.test(day.date || '')) return false;
    const place = weatherPlace();
    const url = 'https://api.open-meteo.com/v1/forecast?latitude=' + place.lat +
      '&longitude=' + place.lon +
      '&daily=weathercode,temperature_2m_max,temperature_2m_min' +
      '&timezone=Asia%2FSeoul&past_days=7&forecast_days=16';
    const btn = $('#weatherFetch');
    if (btn) btn.disabled = true;
    busy(true, '☁️ ' + place.name + ' 날씨를 가져오는 중…');
    try {
      const r = await getText(url);
      if (r.status !== 200) throw new Error('날씨 서버 응답 ' + r.status);
      const obj = readJSON(r.text);
      const daily = obj && obj.daily;
      if (!daily || !Array.isArray(daily.time)) throw new Error('날씨 자료를 읽을 수 없습니다');
      const i = daily.time.indexOf(day.date);
      if (i < 0) {
        toast('이 날짜는 자동으로 받을 수 없습니다 (오늘 기준 7일 전 ~ 15일 후)', 4200);
        return false;
      }
      const key = weatherKeyOf((daily.weathercode || [])[i]);
      const tmin = (daily.temperature_2m_min || [])[i];
      const tmax = (daily.temperature_2m_max || [])[i];
      if (key) day.weather = key;
      if (typeof tmin === 'number' && typeof tmax === 'number') {
        day.temp = '최저 ' + Math.round(tmin) + '° / 최고 ' + Math.round(tmax) + '°';
      }
      await putDay(day);
      await renderDay();
      const label = key && WEATHERS.find(w => w.k === key) ? WEATHERS.find(w => w.k === key).label : '';
      toast(place.name + ' 날씨 · ' + (label || '—') + (day.temp ? ' · ' + day.temp : '') + ' (직접 고칠 수 있어요)', 3600);
      return true;
    } catch (e) {
      toast('날씨를 가져오지 못했습니다: ' + (e.message || e), 4200);
      return false;
    } finally {
      busy(false);
      if (btn) btn.disabled = false;
    }
  }

  /* ---------------- 📍 날씨 지역 고르기 (v1.5.7) ----------------
     두 가지 방법을 함께 둔다.
       ① 이름으로 찾기 — Open-Meteo Geocoding(무료·키 없음). 한국 지명은 잘 못 찾는 일이 있어
          결과에 시·도 이름을 같이 보여 주고, 못 찾으면 아래 빠른 선택을 안내한다.
       ② 현재 위치 — 브라우저 위치(아이패드 Safari·PC). 안드로이드 앱·거부·실패 때는
          검색을 안내한다(설정을 망가뜨리지 않는다).
     고른 지역은 설정(localStorage)에 저장되고, 화면·안내 문구에 그 이름이 나온다. */
  const wpState = { results: [], busy: false };
  function openWeatherPlace() {
    const m = $('#weatherPlaceModal');
    if (!m) return;
    wpState.results = [];
    const q = $('#wpQuery');
    if (q) q.value = '';
    paintWeatherPlace();
    paintWpResults();
    const note = $('#wpNote');
    if (note) note.textContent = '지역 이름을 한글로 넣고 [찾기]를 누르거나, 아래에서 고르세요. 날씨는 Open-Meteo(무료)에서 받습니다.';
    m.classList.remove('hidden');
    setTimeout(() => { if (q) q.focus(); }, 60);
  }
  function closeWeatherPlace() {
    const m = $('#weatherPlaceModal');
    if (m) m.classList.add('hidden');
  }
  function paintWpResults() {
    const host = $('#wpResults');
    if (!host) return;
    if (!wpState.results.length) {
      host.innerHTML = '';
      const presets = $('#wpPresets');
      if (presets) presets.classList.remove('hidden');
      return;
    }
    host.innerHTML = wpState.results.map((r, i) =>
      `<button type="button" class="wp-item" data-wp="${i}">
        <span class="wp-name">${esc(r.name)}</span>
        <span class="wp-sub">${esc(r.sub || '')}</span>
      </button>`).join('');
    $$('#wpResults .wp-item').forEach(b => b.addEventListener('click', () => {
      const r = wpState.results[Number(b.dataset.wp)];
      if (!r) return;
      setWeatherPlace({ name: r.label, lat: r.lat, lon: r.lon });
      closeWeatherPlace();
    }));
  }
  /** 지역 이름 검색 — Open-Meteo Geocoding */
  async function searchWeatherPlace(query) {
    const q = String(query == null ? ($('#wpQuery') || {}).value : query).trim();
    const note = $('#wpNote');
    if (!q) {
      if (note) note.textContent = '지역 이름을 적어 주세요. 예) 부산, 울산, 제주';
      return [];
    }
    if (wpState.busy) return wpState.results;
    wpState.busy = true;
    if (note) note.textContent = `‘${q}’ 를 찾는 중…`;
    try {
      const url = 'https://geocoding-api.open-meteo.com/v1/search?name=' + encodeURIComponent(q) +
        '&language=ko&count=8&format=json';
      const r = await netRequest('', 'GET', url, {});
      if (r.status !== 200) throw new Error('지역 검색 서버 응답 ' + r.status);
      const obj = readJSON(r.body) || {};
      const list = Array.isArray(obj.results) ? obj.results : [];
      wpState.results = list.map(it => {
        const name = String(it.name || '').trim();
        const admin1 = String(it.admin1 || '').trim();
        const country = String(it.country_code || '').toUpperCase();
        const subs = [admin1, country && country !== 'KR' ? (it.country || country) : ''].filter(Boolean);
        return {
          name: name || q,
          sub: subs.join(' · '),
          label: (admin1 && admin1 !== name) ? (admin1 + ' ' + name) : name,
          lat: Number(it.latitude), lon: Number(it.longitude)
        };
      }).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon));
      paintWpResults();
      if (note) {
        note.textContent = wpState.results.length
          ? '찾은 곳을 누르면 그 지역으로 저장합니다.'
          : `‘${q}’ 로는 찾지 못했습니다 — 아래 빠른 선택에서 고르거나, 더 짧게(예: 부산) 넣어 보세요.`;
      }
      return wpState.results;
    } catch (e) {
      if (note) note.textContent = '지역을 찾지 못했습니다(' + (e.message || e) + ') · 인터넷 연결을 확인하거나 아래에서 골라 주세요.';
      return [];
    } finally {
      wpState.busy = false;
    }
  }
  /** 현재 위치로 잡기 — 위치를 받고, 가능하면 동네 이름까지 찾아 저장한다 */
  async function useCurrentWeatherPlace() {
    const note = $('#wpNote');
    const btn = $('#wpHere');
    if (!navigator.geolocation) {
      if (note) note.textContent = '이 기기에서는 현재 위치를 쓸 수 없습니다 — 위에서 이름으로 찾아 주세요.';
      return null;
    }
    if (btn) btn.disabled = true;
    if (note) note.textContent = '현재 위치를 확인하는 중…';
    try {
      const pos = await new Promise((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(resolve, reject,
          { enableHighAccuracy: false, timeout: 12000, maximumAge: 300000 });
      });
      const lat = Number(pos.coords.latitude), lon = Number(pos.coords.longitude);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) throw new Error('위치 값을 읽지 못했습니다');
      let name = '현재 위치';
      try {
        const r = await netRequest('', 'GET',
          `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${lat}&longitude=${lon}&localityLanguage=ko`, {});
        if (r.status === 200) {
          const j = readJSON(r.body) || {};
          const parts = [j.city || j.principalSubdivision || '', j.locality || ''].filter(Boolean);
          const uniq = parts.filter((v, i, a) => a.indexOf(v) === i);
          if (uniq.length) name = uniq.join(' ');
        }
      } catch (e) { /* 이름을 못 찾아도 좌표로는 날씨를 받을 수 있다 */ }
      setWeatherPlace({ name, lat, lon });
      closeWeatherPlace();
      return { name, lat, lon };
    } catch (e) {
      const why = (e && e.code === 1) ? '위치 권한이 꺼져 있습니다'
        : (e && e.code === 3) ? '위치 확인이 시간을 넘었습니다'
        : (e && e.message) ? e.message : '위치를 읽지 못했습니다';
      if (note) note.textContent = `${why} — 위에서 지역 이름으로 찾아 주시면 바로 됩니다.`;
      return null;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  /* ---------------- 날짜별 입력 격리 ----------------
     날짜를 옮길 때 (1) 늦게 도착한 옛 날짜의 읽기가 새 화면을 덮어쓰지 않게 하고,
     (2) 아직 저장되지 않은 입력은 그 입력이 적힌 날짜에 마저 저장해
     다른 날짜의 기록에 섞이지 않게 한다. */
  const dayLoad = { seq: 0 };
  /** 지금 화면에 보이는 날짜의 기록 — 화면 날짜와 다르면 null (엉뚱한 날짜에 쓰지 않는다) */
  function dayForEdit() {
    return (state.dayData && state.dayData.date === state.day) ? state.dayData : null;
  }
  const pendingDayEdits = new Set();
  /** 지연 저장 — ms 뒤 run() 을 실행한다. 날짜를 옮기면 flushDayEdits() 가 즉시 실행한다. */
  function deferDayEdit(run, ms) {
    const rec = { timer: 0, run };
    rec.timer = setTimeout(() => { pendingDayEdits.delete(rec); rec.timer = 0; run(); }, ms);
    pendingDayEdits.add(rec);
    return rec;
  }
  function cancelDayEdit(rec) {
    if (!rec) return;
    if (rec.timer) clearTimeout(rec.timer);
    rec.timer = 0;
    pendingDayEdits.delete(rec);
  }
  /** 입력 중이던 칸을 지금 값으로 확정한다(포커스 해제 → change 이벤트 유도). */
  function commitFocusedInput() {
    const el = document.activeElement;
    if (!el || el === document.body || typeof el.blur !== 'function') return;
    if (el.id === 'medTime') return;           // 복용 시각은 아래 medTime 로직이 직접 처리한다
    el.blur();
  }
  function flushDayEdits() {
    Array.from(pendingDayEdits).forEach(rec => {
      if (!rec.timer) { pendingDayEdits.delete(rec); return; }
      clearTimeout(rec.timer);
      rec.timer = 0;
      pendingDayEdits.delete(rec);
      try { rec.run(); } catch (e) { /* 저장 실패해도 화면 이동은 계속 */ }
    });
  }

  /* ---------------- 저장소 (IndexedDB) ---------------- */
  const DB_NAME = 'nurungji-diary';
  const DB_VER = 3;
  let dbPromise = null;
  function db() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VER);
      req.onupgradeneeded = () => {
        const d = req.result;
        if (!d.objectStoreNames.contains('days')) d.createObjectStore('days', { keyPath: 'date' });
        if (!d.objectStoreNames.contains('photos')) {
          const st = d.createObjectStore('photos', { keyPath: 'id' });
          st.createIndex('day', 'day', { unique: false });
        }
        if (!d.objectStoreNames.contains('meta')) d.createObjectStore('meta', { keyPath: 'k' });
        if (!d.objectStoreNames.contains('months')) d.createObjectStore('months', { keyPath: 'month' });
        // v1.1.4 — 월별 메모(1월~12월 자유 배치 캔버스)는 months(예전 정산 보관함)와 따로 둔다
        if (!d.objectStoreNames.contains('memos')) d.createObjectStore('memos', { keyPath: 'month' });
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return dbPromise;
  }
  function tx(store, mode) { return db().then(d => d.transaction(store, mode).objectStore(store)); }
  function reqP(r) { return new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); }); }

  function emptyDay(date) {
    return {
      date, weather: null, temp: '', shift: null, mood: '', moods: [], memo: '', schedules: [], photos: [],
      meals: { breakfast: '', lunch: '', dinner: '', snack: '' },
      meds: { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
      shopping: [],
      account: { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null },
      evCharge: '',                       // ⚡ 전기차 충전 금액 (숫자만, 원) — v1.2.1
      journal: [],                        // 📔 일일일지 — {id, time, title, text} (v1.5.9)
      updatedAt: 0
    };
  }
  /** 📔 일일일지 항목 — 시간·제목·내용. 예전 기록에는 없으니 빈 배열로 둔다 (v1.5.9) */
  function normalizeJournal(list) {
    if (!Array.isArray(list)) return [];
    const out = [];
    for (const it of list) {
      if (!it || typeof it !== 'object') continue;
      const time = normalizeHM(it.time || '');
      const title = String(it.title == null ? '' : it.title).slice(0, 120);
      const text = String(it.text == null ? '' : it.text).slice(0, 4000);
      if (!title && !text && !time) continue;
      out.push({ id: it.id || newId(), time: time, title: title, text: text, at: Number(it.at) || 0 });
    }
    return out.sort((a, b) => (a.time || '99:99').localeCompare(b.time || '99:99'));
  }
  function journalOf(day) { return (day && Array.isArray(day.journal)) ? day.journal : []; }
  /** 종이·PDF 칸에 적을 한 줄 — 제목이 있으면 제목, 없으면 내용 첫 줄 */
  function journalLineText(it) {
    const t = String((it && it.title) || '').trim();
    if (t) return t;
    const body = String((it && it.text) || '').replace(/\s*\n+\s*/g, ' ').trim();
    return body.length > 44 ? body.slice(0, 44) + '…' : body;
  }
  function normalizeDay(d) {
    if (!d.meals || typeof d.meals !== 'object') d.meals = { breakfast: '', lunch: '', dinner: '', snack: '' };
    MEAL_KEYS.forEach(k => { if (typeof d.meals[k] !== 'string') d.meals[k] = ''; });
    if (!d.meds || typeof d.meds !== 'object') d.meds = {};
    // 예전(아침·점심·저녁 3버튼) 기록은 '하루 1회 복용'으로 한 번 옮긴다.
    MED_LEGACY_KEYS.forEach(k => { d.meds[k] = !!d.meds[k]; });
    if (typeof d.meds.done !== 'boolean') d.meds.done = MED_LEGACY_KEYS.some(k => d.meds[k]);
    if (typeof d.meds.time !== 'string' || !/^\d{2}:\d{2}$/.test(d.meds.time)) d.meds.time = '';
    if (!d.meds.done) d.meds.time = '';
    if (typeof d.meds.note !== 'string') d.meds.note = '';
    // 기분·상태 이모티콘 — v1.3.6 부터 여러 개. 예전 기록의 day.mood 문자열도 그대로 읽는다
    const moods = Array.isArray(d.moods) ? d.moods.filter(k => MOOD_KEYS.has(k)) : [];
    const legacyMood = (typeof d.mood === 'string' && MOOD_KEYS.has(d.mood)) ? d.mood : '';
    d.moods = (moods.length ? moods : (legacyMood ? [legacyMood] : [])).filter((k, i, a) => a.indexOf(k) === i);
    d.mood = d.moods[0] || '';
    // ⚡ 전기차 충전 금액 — 숫자만 남긴다 (v1.2.1). 예전 기록에는 없으니 빈 값으로 둔다
    d.evCharge = onlyDigits(d.evCharge).slice(0, 12);
    // 장보기(v1.1.7에서 화면에서 뺐다) — 예전 기록·백업은 그대로 보관한다
    if (!Array.isArray(d.shopping)) d.shopping = [];
    if (!Array.isArray(d.schedules)) d.schedules = [];
    if (!Array.isArray(d.photos)) d.photos = [];
    d.journal = normalizeJournal(d.journal);          // 📔 일일일지 (v1.5.9)
    // 주간 종이 MEMO 칸 (v1.4.0) — 그 주 일요일 기록에 담는다
    if (d.weekMemo && typeof d.weekMemo === 'object') normalizeWeekMemo(d.weekMemo);
    // ✍️ 손글씨·그림 (v1.5.7) — 벡터 획. 모양이 깨졌으면 없는 것으로 둔다
    if (d.draw) d.draw = normalizeDraw(d.draw) || null;
    if (!d.account || typeof d.account !== 'object') d.account = { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null };
    ['amount', 'profit', 'pension', 'isa', 'note'].forEach(k => { if (typeof d.account[k] !== 'string') d.account[k] = ''; });
    if (!Array.isArray(d.account.photos)) d.account.photos = [];
    if (d.account.index && typeof d.account.index !== 'object') d.account.index = null;
    return d;
  }
  async function getDay(date) {
    const st = await tx('days', 'readonly');
    const row = await reqP(st.get(date));
    return normalizeDay(row || emptyDay(date));
  }
  async function getDaysRange(startIso, endIso) {
    const st = await tx('days', 'readonly');
    const range = IDBKeyRange.bound(startIso, endIso);
    const rows = await reqP(st.getAll(range));
    const map = {};
    rows.forEach(r => { map[r.date] = normalizeDay(r); });
    return map;
  }
  async function getAllDays() {
    const st = await tx('days', 'readonly');
    return (await reqP(st.getAll())).map(normalizeDay);
  }
  async function putDay(day) {
    day.updatedAt = Date.now();
    evMonthCache.delete(String(day.date || '').slice(0, 7));   // 그 달 전기차 충전 합계를 다시 센다
    const st = await tx('days', 'readwrite');
    await reqP(st.put(day));
  }
  async function deleteDay(date) {
    const st = await tx('days', 'readwrite');
    await reqP(st.delete(date));
    const photos = await photosOfDay(date);
    const pst = await tx('photos', 'readwrite');
    for (const p of photos) await reqP(pst.delete(p.id));
  }
  async function getPhoto(id) {
    const st = await tx('photos', 'readonly');
    return await reqP(st.get(id));
  }
  async function photosOfDay(date) {
    const st = await tx('photos', 'readonly');
    return await reqP(st.index('day').getAll(date));
  }
  async function putPhoto(rec) {
    const st = await tx('photos', 'readwrite');
    await reqP(st.put(rec));
  }
  async function deletePhoto(id) {
    const st = await tx('photos', 'readwrite');
    await reqP(st.delete(id));
  }

  /* -------- 월별 정산 보관함 저장소 -------- */
  const DEFAULT_ARCHIVE_ITEMS = [
    { key: 'maintenance', title: '🏢 관리비 영수증' },
    { key: 'payroll', title: '💵 급여 명세서' },
    { key: 'assets', title: '💰 월말 자산 현황' }
  ];
  function emptyMonth(month) {
    return {
      month: month,
      items: DEFAULT_ARCHIVE_ITEMS.map(function (d) {
        return { id: 'm_' + d.key, key: d.key, title: d.title, custom: false, amount: '', memo: '', photos: [] };
      }),
      updatedAt: 0
    };
  }
  function normalizeMonth(m, month) {
    if (!m || !Array.isArray(m.items)) return emptyMonth(month || (m && m.month) || '');
    m.items.forEach(function (it) {
      if (!it.id) it.id = newId();
      if (typeof it.title !== 'string' || !it.title) it.title = '항목';
      if (typeof it.amount !== 'string') it.amount = '';
      if (typeof it.memo !== 'string') it.memo = '';
      if (!Array.isArray(it.photos)) it.photos = [];
      it.custom = !!it.custom;
    });
    DEFAULT_ARCHIVE_ITEMS.forEach(function (d) {
      if (!m.items.some(function (it) { return it.key === d.key; })) {
        m.items.unshift({ id: 'm_' + d.key, key: d.key, title: d.title, custom: false, amount: '', memo: '', photos: [] });
      }
    });
    return m;
  }
  async function getMonth(month) {
    const st = await tx('months', 'readonly');
    const row = await reqP(st.get(month));
    return normalizeMonth(row, month);
  }
  async function putMonth(m) {
    m.updatedAt = Date.now();
    const st = await tx('months', 'readwrite');
    await reqP(st.put(m));
  }
  async function getAllMonths() {
    const st = await tx('months', 'readonly');
    const rows = await reqP(st.getAll());
    return rows.map(function (m) { return normalizeMonth(m, m.month); });
  }

  /* -------- 월별 메모 — 1월~12월 자유 배치 캔버스 --------
     캔버스는 가로 A4(297:210)와 같은 비율이다. 사진·글상자의 자리는
     캔버스 안 백분율(x, y, w, h)이라 폰 화면에서 놓은 그대로
     1년 PDF의 가로 A4 페이지에 찍힌다. */
  const MEMO_RATIO = 297 / 210;
  const MEMO_MIN_W = 5, MEMO_MIN_H = 3;
  function clampNum(v, lo, hi) { return Math.max(lo, Math.min(hi, Number(v) || 0)); }
  function memoMonthKey(d) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; }
  function memoYearMonth(key) { const [y, m] = String(key).split('-').map(Number); return { year: y, month: m }; }

  /** 예전 ‘월별 정산 · 자료 보관함’ 사진을 캔버스 아이템으로 옮긴다 */
  function memoItemsFromLegacy(legacy) {
    const items = [];
    let i = 0;
    ((legacy && legacy.items) || []).forEach(function (it) {
      (it.photos || []).forEach(function (p) {
        if (!p || !p.id) return;
        const ar = (p.w && p.h) ? (p.w / p.h) : 0.78;
        let h = 34, w = h * ar / MEMO_RATIO;
        if (w > 62) { w = 62; h = w * MEMO_RATIO / ar; }
        const col = i % 3, row = Math.floor(i / 3);
        items.push({
          id: 'lm_' + p.id, type: 'photo', photoId: p.id, ar: ar,
          x: clampNum(5 + col * (w + 4), 0, 100 - w),
          y: clampNum(7 + row * (h + 4), 0, 100 - h),
          w: w, h: h, z: i + 1
        });
        i++;
      });
    });
    return items;
  }

  /** 사진 상자(w·h)를 사진 비율에 꼭 맞춘다 (v1.2.0).
      자르기로 사진 비율이 바뀌어도 상자가 예전 비율로 남아 있으면, object-fit: contain 이
      상자 안에 투명 여백을 만들어 ‘사진이 왼쪽 끝까지 안 간다’처럼 보인다.
      → 폭을 기준으로 높이를 다시 계산하고, 캔버스를 넘치면 높이 100%에 맞춰 폭을 줄인다. */
  function fitMemoPhotoBox(it) {
    const ar = Number(it.ar) || 0.75;
    let h = it.w * MEMO_RATIO / ar;
    if (h > 100) {
      h = 100;
      it.w = clampNum(h * ar / MEMO_RATIO, MEMO_MIN_W, 100);
      h = it.w * MEMO_RATIO / ar;
    }
    it.h = clampNum(h, MEMO_MIN_H, 100);
    return it;
  }

  function normalizeMemo(m, month) {
    if (!m || typeof m !== 'object') m = {};
    m.month = month || m.month || '';
    if (!Array.isArray(m.items)) m.items = [];
    m.items = m.items.filter(function (it) { return it && (it.type === 'note' || (it.type === 'photo' && it.photoId)); });
    const seen = new Set();
    m.items.forEach(function (it) {
      if (!it.id || seen.has(it.id)) it.id = newId();
      seen.add(it.id);
      it.w = clampNum(it.w, MEMO_MIN_W, 100);
      it.z = Number(it.z) || 1;
      if (it.type === 'note') {
        it.h = clampNum(it.h, MEMO_MIN_H, 100);
        if (typeof it.text !== 'string') it.text = '';
      } else {
        it.ar = Number(it.ar) || 0.75;
        fitMemoPhotoBox(it);          // 예전에 자른 사진도 상자 비율을 바로 맞춘다
      }
      it.x = clampNum(it.x, 0, 100 - it.w);
      it.y = clampNum(it.y, 0, 100 - it.h);
    });
    if (typeof m.note !== 'string') m.note = '';
    return m;
  }

  /** 그 달 메모 — 아직 없으면 예전 보관함 사진을 옮겨 첫 캔버스를 만든다 */
  async function getMemo(month) {
    const st = await tx('memos', 'readonly');
    const row = await reqP(st.get(month));
    if (row) return normalizeMemo(row, month);
    const legacy = await getMonth(month);
    const items = memoItemsFromLegacy(legacy);
    const rec = { month: month, items: items, note: '', updatedAt: 0 };
    if (items.length) {
      rec.migratedFrom = 'archive';
      rec.migratedAt = Date.now();
      rec.migratedCount = items.length;
      await putMemo(rec);
    }
    return rec;
  }
  async function putMemo(m) {
    m.updatedAt = Date.now();
    const st = await tx('memos', 'readwrite');
    await reqP(st.put(m));
  }
  async function getAllMemos() {
    const st = await tx('memos', 'readonly');
    const rows = await reqP(st.getAll());
    return rows.map(function (m) { return normalizeMemo(m, m.month); });
  }

  /* ---------------- 설정 ---------------- */
  const SETTINGS_KEY = 'nurungji.settings.v1';
  const settings = Object.assign({
    calClientId: '', driveClientId: '', clientSecret: '',
    googleNative: false, googleEmail: '', googleExpiresAt: 0, googleScopes: [],
    accountMode: 'auto',              // auto | off | always
    weatherPlace: null,               // ☁️ 날씨 지역 { name, lat, lon } — 비어 있으면 서울 (v1.5.7)
    dayFields: null,                  // 📋 일간 화면에 보일 항목 (v1.5.9) — null 이면 모두 보임
    dayOrder: null,                   // ⇅ 일간 화면 카드 순서 (v1.7.2) — null 이면 기본 순서
    photoSaveMode: 'optimized',       // 🖼️ 사진 저장 화질·용량 (v1.7.8) — optimized(기본) | original
    dayFieldsAt: 0,                   // 이 설정을 마지막으로 바꾼 시각 (동기화에서 새것이 이긴다)
    lastExportAt: 0, lastBackupAt: 0, lastSyncAt: 0,
    /* 📅 구글 캘린더 비공개 iCal 주소 (v1.7.1) — 개인 비밀 주소라 이 기기 localStorage 에만 둔다.
       동기화 파일·백업 JSON·공개 저장소에는 절대 넣지 않는다. */
    icsUrl: '', icsLastFetchAt: 0, icsLastCount: 0, icsLastAdded: 0, icsLastError: ''
  }, readJSON(localStorage.getItem(SETTINGS_KEY)) || {});
  function saveSettings() { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)); } catch (e) { /* 용량 초과 등 */ } }

  /* ============================================================
     🖼️ 사진 저장 화질·용량 (v1.7.8)
     — 비공개 저장소 백업이 한 달도 안 돼 66MB 넘게 차오른 원인은 일반 사진을 폰 원본
       해상도(4000px)·JPEG 95% 그대로 담았기 때문이다(장당 3.4~4.5MB).
     — 기본값 'optimized': 일반 사진은 긴 변 1600px·JPEG 85%, 계좌 캡처는 긴 변 1200px·82%.
       (계좌 캡처 OCR 은 저장 전에 '원본 파일'에서 먼저 읽는다 — 글자 인식 정확도 유지)
     — 'original' 은 예전처럼 원본 해상도·화질 그대로(다시 담을 때 JPEG 95%).
     — 이미 저장·동기화된 사진은 건드리지 않고, 새로 추가·자르기하는 사진부터 적용한다.
     — 저장: localStorage(settings.photoSaveMode) · JSON 백업(prefs) · 동기화(prefs)
     ============================================================ */
  const PHOTO_SAVE_SPEC = {
    optimized: {
      day: { maxSide: 1600, quality: 0.85 },
      account: { maxSide: 1200, quality: 0.82 },
      cropMaxSide: 1600
    },
    original: {
      day: { maxSide: 0, quality: 0.95 },
      account: { maxSide: 0, quality: 0.95 },
      cropMaxSide: 0
    }
  };
  function normalizePhotoSaveMode(v) { return v === 'original' ? 'original' : 'optimized'; }
  function photoSaveMode() { return normalizePhotoSaveMode(settings.photoSaveMode); }
  function photoSaveSpec(cat) {
    const m = photoSaveMode();
    const spec = PHOTO_SAVE_SPEC[m] || PHOTO_SAVE_SPEC.optimized;
    return Object.assign({ mode: m, cropMaxSide: spec.cropMaxSide },
      (cat === 'account' ? spec.account : spec.day));
  }
  function photoSaveShortText() {
    return photoSaveMode() === 'original'
      ? '원본 화질 그대로 저장됩니다'
      : '용량 최적화로 저장됩니다 (긴 변 1600px · JPEG 85%)';
  }
  function setPhotoSaveMode(mode) {
    settings.photoSaveMode = normalizePhotoSaveMode(mode);
    settings.dayFieldsAt = Date.now();    // 항목 표시 설정과 같은 시각 하나로 동기화 경쟁을 가린다
    saveSettings();
    paintPhotoSaveMode();
  }
  function paintPhotoSaveMode() {
    const mode = photoSaveMode();
    $$('#photoSaveSeg .seg-btn').forEach(b => {
      const on = b.dataset.photoMode === mode;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    const note = $('#photoSaveNote');
    if (note) {
      note.textContent = mode === 'original'
        ? '지금은 원본 화질 그대로 — 고른 사진을 다시 줄이지 않고 보관합니다 (다시 담을 때 JPEG 95%). 새 사진부터 적용됩니다.'
        : '지금은 용량 최적화 — 일반 사진은 긴 변 1600px · JPEG 85%, 계좌 캡처는 OCR을 원본에서 먼저 읽은 뒤 긴 변 1200px · 82%로 보관합니다. 새 사진부터 적용됩니다.';
    }
    const dh = $('#dayPhotoHint');
    if (dh) dh.textContent = photoSaveMode() === 'original'
      ? '사진은 원본 화질 그대로 저장됩니다 (설정에서 용량 최적화로 바꿀 수 있습니다).'
      : '사진은 용량 최적화로 저장됩니다 (긴 변 1600px · JPEG 85%) · 설정에서 원본 화질로 바꿀 수 있습니다.';
    const mh = $('#memoHint');
    if (mh) mh.textContent = '종이처럼 보는 화면입니다 · 🖼️ 사진 배치를 켜면 옮기고 크기를 바꿉니다 · ＋ 사진은 ' + photoSaveShortText();
    const ma = $('#memoAddPhoto');
    if (ma) ma.title = photoSaveShortText();
  }

  /* ============================================================
     📋 일간 화면 항목 켜고 끄기 (v1.5.9)
     — 다른 사람에게 공개판을 건네면 ‘나는 필요 없는 항목’이 있다는 말에 맞춰,
       일간 화면의 카드와 주간 종이·PDF 의 그 줄을 항목별로 숨길 수 있게 했다.
     — 기본값은 **모두 보임(ON)** 이라 지금 쓰던 화면은 그대로다. 끈 항목만 false 로 저장한다.
     — 저장: localStorage(settings.dayFields) · JSON 백업(prefs) · 드라이브 동기화(prefs)
     ============================================================ */
  const DAY_FIELD_DEFS = [
    { k: 'weather', label: '☁️ 날씨', desc: '날씨 버튼 · 기온 메모 · 주간 칸 날씨' },
    { k: 'shift', label: '🕒 근무현황', desc: '오전근무·휴무 같은 근무조' },
    { k: 'ev', label: '⚡ 전기차 충전', desc: '충전 금액 · 이번 달 합계' },
    { k: 'meds', label: '💊 약 복용', desc: '복용 체크 · 시간 · 약 메모' },
    { k: 'mood', label: '😊 기분 · 상태', desc: '기분 이모티콘' },
    { k: 'meals', label: '🍽️ 오늘의 식단', desc: '점심 · 저녁' },
    { k: 'schedule', label: '📅 그날 스케줄', desc: '시간별 일정' },
    { k: 'journal', label: '📔 일일일지', desc: '시간별 일지 항목 (추가·삭제)' },
    { k: 'memo', label: '📝 하루 일과 메모', desc: '자유롭게 쓰는 메모' },
    { k: 'photos', label: '🖼️ 사진 첨부', desc: '사진 고르기 · 종이에 붙이기' },
    { k: 'draw', label: '✍️ 손글씨 · 그림', desc: '손글씨 판(종이의 그날 칸)' },
    { k: 'account', label: '📊 내 계좌 현황', desc: '코스피 · 퇴직연금 · ISA' }
  ];
  const DAY_FIELD_KEYS = DAY_FIELD_DEFS.map(d => d.k);
  /** 그 항목을 화면·종이·PDF 에 보일지 — 저장된 값이 없거나 true 면 보인다 (기본 모두 ON) */
  function dayFieldsOn(key) {
    const f = settings.dayFields;
    if (!f || typeof f !== 'object') return true;
    return f[key] !== false;
  }
  function dayFieldsComplete() {
    const out = {};
    DAY_FIELD_KEYS.forEach(k => { out[k] = dayFieldsOn(k); });
    return out;
  }
  function setDayField(key, on) {
    if (DAY_FIELD_KEYS.indexOf(key) < 0) return;
    const next = dayFieldsComplete();
    next[key] = !!on;
    settings.dayFields = next;
    settings.dayFieldsAt = Date.now();
    saveSettings();
    paintDayFields();
  }
  function resetDayFields() {
    const all = {};
    DAY_FIELD_KEYS.forEach(k => { all[k] = true; });
    settings.dayFields = all;
    settings.dayFieldsAt = Date.now();
    saveSettings();
    paintDayFields();
  }
  /* ============================================================
     ⇅ 일간 화면 카드 순서 바꾸기 (v1.7.2)
     — settings.dayOrder 에 항목 키 12개의 차례를 저장한다(null 이면 기본 순서).
     — 화면에는 각 카드의 CSS order 로만 반영해 DOM 구조·기존 저장 구조는 그대로 둔다.
     — 저장: localStorage(settings.dayOrder) · JSON 백업(prefs) · 드라이브/GitHub 동기화(prefs)
     ============================================================ */
  function normalizeDayOrder(list) {
    const out = [];
    (Array.isArray(list) ? list : []).forEach(k => {
      if (DAY_FIELD_KEYS.indexOf(k) >= 0 && out.indexOf(k) < 0) out.push(k);
    });
    DAY_FIELD_KEYS.forEach(k => { if (out.indexOf(k) < 0) out.push(k); });
    return out;
  }
  function dayOrderList() { return normalizeDayOrder(settings.dayOrder); }
  function isDefaultDayOrder(list) {
    const l = normalizeDayOrder(list || settings.dayOrder);
    return l.every((k, i) => k === DAY_FIELD_KEYS[i]);
  }
  function setDayOrder(list) {
    const next = normalizeDayOrder(list);
    settings.dayOrder = isDefaultDayOrder(next) ? null : next;
    settings.dayFieldsAt = Date.now();    // 항목 표시 설정과 같은 시각 하나로 동기화 경쟁을 가린다
    saveSettings();
    paintDayFields();
  }
  function resetDayOrder() {
    settings.dayOrder = null;
    settings.dayFieldsAt = Date.now();
    saveSettings();
    paintDayFields();
  }
  function moveDayField(key, dir) {
    const list = dayOrderList();
    const i = list.indexOf(key);
    const j = i + (dir < 0 ? -1 : 1);
    if (i < 0 || j < 0 || j >= list.length) return false;
    const t = list[i]; list[i] = list[j]; list[j] = t;
    setDayOrder(list);
    return true;
  }
  function dayFieldDef(k) {
    return DAY_FIELD_DEFS.find(d => d.k === k) || { k: k, label: k, desc: '' };
  }
  /** 카드를 저장한 차례대로 놓는다 — .day-scroll 이 flex(폰)든 grid(넓은 PC)든 order 가 먹는다 */
  function applyDayOrder() {
    const list = dayOrderList();
    $$('#dayView [data-field]').forEach(el => {
      const i = list.indexOf(el.dataset.field);
      el.style.order = i >= 0 ? String(i + 1) : '';
    });
    const bar = document.querySelector('#dayView .day-order-bar');
    if (bar) bar.style.order = '0';
    const foot = document.querySelector('#dayView .day-foot');
    if (foot) foot.style.order = '99';
  }
  function paintDayOrderPanel() {
    const host = $('#dayOrderList');
    if (!host) return;
    const list = dayOrderList();
    host.innerHTML = list.map((k, i) => {
      const d = dayFieldDef(k);
      return `<div class="do-row" data-order-key="${k}">
        <span class="do-num">${i + 1}</span>
        <span class="do-label">${d.label}</span>
        <span class="do-btns">
          <button type="button" class="mini-btn do-btn do-up" data-order-key="${k}" data-dir="-1"${i === 0 ? ' disabled' : ''} aria-label="${esc(d.label)} 위로">▲ 위로</button>
          <button type="button" class="mini-btn do-btn do-down" data-order-key="${k}" data-dir="1"${i === list.length - 1 ? ' disabled' : ''} aria-label="${esc(d.label)} 아래로">▼ 아래로</button>
        </span>
      </div>`;
    }).join('');
    $$('#dayOrderList .do-btn').forEach(b => b.addEventListener('click', () => {
      const key = b.dataset.orderKey, dir = Number(b.dataset.dir);
      if (!moveDayField(key, dir)) return;
      const again = document.querySelector(`#dayOrderList .do-btn[data-order-key="${key}"][data-dir="${dir}"]`);
      if (again && !again.disabled) { try { again.focus(); } catch (e) { /* 무시 */ } }
    }));
    const note = $('#dayOrderNote');
    if (note) {
      note.textContent = isDefaultDayOrder(list)
        ? '기본 순서입니다'
        : '바꾼 순서가 이 기기에 저장되었습니다 · 동기화하면 다른 기기에도 함께 적용됩니다';
    }
  }
  /** 일간 화면의 카드 중 꺼 둔 항목을 숨기고(계좌 카드의 개장일 규칙과 겹치지 않게 클래스로만) 저장한 차례로 놓는다 */
  function paintDayFields() {
    $$('#dayView [data-field]').forEach(el => {
      const k = el.dataset.field;
      el.classList.toggle('field-off', !dayFieldsOn(k));
    });
    applyDayOrder();
    paintDayFieldsPanel();
  }
  function paintDayFieldsPanel() {
    const host = $('#dayFieldsList');
    if (!host) return;
    host.innerHTML = DAY_FIELD_DEFS.map(d => `
      <label class="df-row" for="df_${d.k}">
        <input type="checkbox" id="df_${d.k}" data-field-key="${d.k}"${dayFieldsOn(d.k) ? ' checked' : ''}>
        <span class="df-label">${d.label}</span>
        <span class="df-desc">${esc(d.desc)}</span>
      </label>`).join('');
    $$('#dayFieldsList input[data-field-key]').forEach(box => {
      box.addEventListener('change', () => {
        setDayField(box.dataset.fieldKey, box.checked);
        refreshAfterFieldChange();
      });
    });
    const note = $('#dayFieldsNote');
    if (note) {
      const off = DAY_FIELD_KEYS.filter(k => !dayFieldsOn(k)).length;
      note.textContent = off
        ? `${off}개 항목을 숨겼습니다 · 적어 둔 내용은 그대로 저장되어 있습니다`
        : '모든 항목을 보입니다 (기본값)';
    }
    paintDayOrderPanel();
  }
  /** 항목을 켜고 끈 뒤 지금 보는 화면을 다시 그린다 — 주간 종이·PDF 도 같은 설정을 쓴다 */
  function refreshAfterFieldChange() {
    if (state.view === 'day') { renderDay().catch(() => {}); return; }
    if (state.view === 'week' && state.weekMode === 'diary') { renderWeekDiary().catch(() => {}); return; }
    if (state.view === 'week') { renderWeek().catch(() => {}); }
    if (state.view === 'month') { renderMonth().catch(() => {}); }
  }
  /** 동기화·백업에서 받은 항목·순서 설정 — 더 새것일 때만 이 기기에 적용한다 (v1.5.9 · dayOrder v1.7.2) */
  function applyPrefs(prefs) {
    if (!prefs || typeof prefs !== 'object') return false;
    const ts = Number(prefs.updatedAt || prefs.dayFieldsAt || 0);
    const hasFields = !!(prefs.dayFields && typeof prefs.dayFields === 'object');
    const hasOrder = Array.isArray(prefs.dayOrder);
    const hasPhoto = prefs.photoSaveMode === 'optimized' || prefs.photoSaveMode === 'original';
    if (!hasFields && !hasOrder && !hasPhoto) return false;
    if (ts && ts <= Number(settings.dayFieldsAt || 0)) return false;
    if (hasFields) {
      const next = {};
      DAY_FIELD_KEYS.forEach(k => { next[k] = prefs.dayFields[k] !== false; });
      settings.dayFields = next;
    }
    if (hasOrder) {
      const ord = normalizeDayOrder(prefs.dayOrder);
      settings.dayOrder = isDefaultDayOrder(ord) ? null : ord;
    }
    if (hasPhoto) settings.photoSaveMode = normalizePhotoSaveMode(prefs.photoSaveMode);
    settings.dayFieldsAt = ts || Date.now();
    saveSettings();
    paintDayFields();
    paintPhotoSaveMode();
    refreshAfterFieldChange();
    return true;
  }
  function prefsPayload() {
    return {
      dayFields: dayFieldsComplete(),
      dayOrder: dayOrderList(),
      photoSaveMode: photoSaveMode(),
      updatedAt: Number(settings.dayFieldsAt || 0)
    };
  }

  /* ---------------- 안드로이드 브리지 ---------------- */
  const Bridge = window.NurungjiBridge || null;
  const hasBridge = !!Bridge;
  /* 웹(아이패드·브라우저) — 브리지도 PC 로컬 서버도 없는 http(s) 페이지 (v1.5.0) */
  const IS_WEBAPP = !hasBridge && /^https?:$/.test(location.protocol) &&
                    !/^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname);
  /* PC 판 — 이 PC 안의 작은 서버(server.py)가 화면을 보내 준다 (v1.5.5) */
  const IS_PC = !hasBridge && !IS_WEBAPP && /^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname);
  let netSeq = 0;
  const pending = new Map();

  function bridgeCall(fn) {
    return new Promise((resolve, reject) => {
      const id = 'c' + (++netSeq);
      pending.set(id, { resolve, reject });
      try { fn(id); } catch (e) { pending.delete(id); reject(e); }
      setTimeout(() => {
        if (pending.has(id)) { pending.delete(id); reject(new Error('응답 시간 초과')); }
      }, 180000);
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

  /* ---------------- 사진 선택 화질 모드 (v1.2.3) ----------------
     월별 메모 `＋ 사진` 은 원본 해상도·화질 그대로 받아야 하므로 파일을 고르기 전에
     네이티브에 어느 쪽인지 알린다. 일간·계좌 사진은 지금처럼 네이티브가 긴 변 1080px 로 줄여 넘긴다. */
  let photoPickMode = 'daily';
  function setPhotoPickMode(mode) {
    photoPickMode = (mode === 'memo') ? 'memo' : 'daily';
    try {
      if (Bridge && typeof Bridge.setPhotoPickMode === 'function') Bridge.setPhotoPickMode(photoPickMode);
    } catch (e) { /* 브라우저 미리보기에는 네이티브가 없다 */ }
    return photoPickMode;
  }

  /* ---------------- 네트워크 ---------------- */
  const memTokens = {};
  /* v1.5.7 — PC 판은 127.0.0.1 의 작은 서버가 화면을 보내 준다. 네이버 금융처럼
     다른 사이트에 문을 열어 주지 않는(CORS 헤더 없음) 주소는 브라우저가 직접 부르면
     'Failed to fetch' 로 끝난다(안드로이드는 네이티브가 대신 불러 문제 없었음).
     아래 주소들만 PC 서버(/api/net)에 대신 불러 달라고 한다 — 구글 주소는 지금처럼 직접.
     허용 주소는 desktop/server.py 의 NET_ALLOWED 와 같아야 한다. */
  const PC_PROXY_HOSTS = [
    'https://api.finance.naver.com/',
    'https://polling.finance.naver.com/',
    'https://m.stock.naver.com/',
    'https://api.open-meteo.com/',
    'https://geocoding-api.open-meteo.com/',
    'https://api.bigdatacloud.net/'
  ];
  function pcProxyFor(url) {
    return IS_PC && PC_PROXY_HOSTS.some(h => String(url || '').indexOf(h) === 0);
  }
  async function netRequest(clientId, method, url, headers, body) {
    if (hasBridge) return await bridgeCall(id => Bridge.http(id, clientId || '', method, url, JSON.stringify(headers || {}), body || ''));
    if (pcProxyFor(url)) {
      const res = await fetch('/api/net', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, method: method || 'GET', headers: headers || {} })
      });
      let j = null;
      try { j = await res.json(); } catch (e) { j = null; }
      if (!j) throw new Error('PC 서버가 응답하지 않습니다');
      if (j.error) throw new Error(j.error);
      return { status: Number(j.status) || 0, body: j.body || '' };
    }
    const h = Object.assign({}, headers);
    if (clientId && memTokens[clientId]) h.Authorization = 'Bearer ' + memTokens[clientId];
    const res = await fetch(url, { method, headers: h, body: body || undefined });
    return { status: res.status, body: await res.text() };
  }
  async function netUpload(clientId, url, headers, bodyText, method) {
    method = method || 'POST';
    if (!hasBridge) {
      const h = Object.assign({}, headers);
      if (clientId && memTokens[clientId]) h.Authorization = 'Bearer ' + memTokens[clientId];
      const res = await fetch(url, { method, headers: h, body: bodyText });
      return { status: res.status, body: await res.text() };
    }
    const bytes = new TextEncoder().encode(bodyText);
    const id = 'u' + (++netSeq);
    const p = new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
    Bridge.uploadBegin(id, clientId, method, url, JSON.stringify(headers || {}));
    const CHUNK = 280000;
    for (let off = 0; off < bytes.length; off += CHUNK) {
      if (!Bridge.uploadChunk(id, bytesToB64(bytes.subarray(off, off + CHUNK)))) throw new Error('업로드 준비 실패');
    }
    Bridge.uploadEnd(id);
    return await p;
  }
  async function netDownloadText(clientId, url, headers) {
    if (!hasBridge) {
      const h = Object.assign({}, headers);
      if (clientId && memTokens[clientId]) h.Authorization = 'Bearer ' + memTokens[clientId];
      const res = await fetch(url, { headers: h });
      return { status: res.status, body: await res.text() };
    }
    const id = 'd' + (++netSeq);
    const info = await new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
    const parts = [];
    let off = 0;
    while (off < info.size) {
      const b64 = Bridge.cacheRead(id, off, 240000);
      if (!b64) break;
      const bytes = b64ToBytes(b64);
      parts.push(bytes);
      off += bytes.length;
    }
    Bridge.cacheClear(id);
    const total = parts.reduce((n, b) => n + b.length, 0);
    const all = new Uint8Array(total);
    let o = 0;
    for (const b of parts) { all.set(b, o); o += b.length; }
    return { status: info.status, body: new TextDecoder().decode(all) };
  }

  /* ---------------- 사진 ---------------- */
  function loadImage(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => resolve({ img, url });
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('이미지를 읽을 수 없습니다')); };
      img.src = url;
    });
  }
  function drawTo(canvas, img, maxSide) {
    const sw = img.naturalWidth || img.width || 1, sh = img.naturalHeight || img.height || 1;
    const ratio = Math.min(1, maxSide / Math.max(sw, sh));
    canvas.width = Math.max(1, Math.round(sw * ratio));
    canvas.height = Math.max(1, Math.round(sh * ratio));
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  }
  function canvasBlob(canvas, quality) {
    return new Promise(resolve => canvas.toBlob(b => resolve(b), 'image/jpeg', quality));
  }
  /* v1.3.3 — 일간·계좌 사진도 원본 해상도·화질 그대로 보관한다.
     v1.2.3 까지는 일간 사진을 긴 변 1080px · JPEG 0.78 로 줄여 담아 영수증·캡처의 글자가
     알아볼 수 없을 만큼 뭉개졌다(사용자 제보). 이제 사진은 다시 인코딩하지 않고 고른 파일을
     그대로 담아, 크게 보기에서 원본 그대로 읽을 수 있다. */
  const PHOTO_MAX_SIDE = 1080;      // 예전 일간 사진 규격 — 새 사진에는 쓰지 않는다(백업 호환용으로만 남김)
  const PHOTO_QUALITY = 0.95;       // 다시 담아야 할 때(브라우저가 못 읽는 형식)의 화질
  const MEMO_PHOTO_QUALITY = 0.95;  // 월별 메모와 같은 값 — 이름만 옛 호환용
  /** 사진 파일을 담는다 — 설정(용량 최적화/원본)에 따라 해상도·화질을 정한다 (v1.7.8)
      · 용량 최적화(기본): 일반 사진 긴 변 1600px · JPEG 85%, 계좌 캡처 긴 변 1200px · 82%
        (이미 그보다 작은 사진은 키우지 않고, 다시 담은 JPEG 이 원본보다 커지면 원본을 둔다)
      · 원본 화질 그대로: 예전처럼 고른 파일을 다시 인코딩하지 않고 그대로 담는다 */
  async function importPhotoFile(file, dayDate, cat) {
    const { img, url } = await loadImage(file);
    try {
      const nw = img.naturalWidth || img.width || 1, nh = img.naturalHeight || img.height || 1;
      const opt = photoSaveSpec(cat);
      const keepType = /^image\/(jpeg|png|webp)$/i.test(file.type || '');
      let blob = file;
      let outW = nw, outH = nh;
      if (opt.maxSide > 0) {
        const longSide = Math.max(nw, nh);
        const shrunk = longSide > opt.maxSide;
        const targetW = shrunk ? Math.max(1, Math.round(nw * opt.maxSide / longSide)) : nw;
        const targetH = shrunk ? Math.max(1, Math.round(nh * opt.maxSide / longSide)) : nh;
        const full = document.createElement('canvas');
        drawTo(full, img, opt.maxSide);          // maxSide 넘을 때만 비율 유지 축소(작은 사진은 그대로)
        const made = await canvasBlob(full, opt.quality);
        full.width = 0; full.height = 0;          // 큰 캔버스 메모리를 바로 놓아 준다
        // 축소하지 않은 작은 사진이 원본보다 커지면(이미 작게 압축된 PNG 등) 원본을 그대로 둔다.
        // 축소한 사진은 해상도를 낮춘 것이 목적이라 만든 JPEG 을 쓴다.
        if (made && (shrunk || !keepType || made.size < file.size)) {
          blob = made; outW = targetW; outH = targetH;
        }
      } else if (!keepType) {
        // 원본 화질 — 브라우저가 읽을 수 있는 다른 형식만 원본 픽셀 수 그대로 JPEG 95% 로 담는다
        const full = document.createElement('canvas');
        drawTo(full, img, Math.max(nw, nh));      // 해상도 축소 없음
        const made = await canvasBlob(full, opt.quality);
        full.width = 0; full.height = 0;
        if (made) blob = made;
      }
      const thumb = document.createElement('canvas');
      drawTo(thumb, img, 240);
      const tBlob = await canvasBlob(thumb, 0.7);
      thumb.width = 0; thumb.height = 0;
      try { img.src = ''; } catch (e) { /* 무시 */ }
      const rec = {
        id: 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
        day: dayDate, cat: cat || 'day', blob, thumb: tBlob, w: outW, h: outH, ts: Date.now()
      };
      await putPhoto(rec);
      return { id: rec.id, w: rec.w, h: rec.h, ts: rec.ts };
    } finally { URL.revokeObjectURL(url); }
  }
  const urlCache = new Map();
  function revokeAll() { urlCache.forEach(u => URL.revokeObjectURL(u)); urlCache.clear(); }

  /* 주간 종이·큰 그림에 쓰는 ‘선명한’ 사본 (v1.3.12)
     v1.3.9 까지 주간 화면은 목록용 썸네일(긴 변 240px)을 그대로 그렸다. 날짜 칸 폭이 200px 을
     넘고 확대하면 더 커지므로 240px 을 늘려 그리면 문서 사진의 글자가 뭉개졌다(사용자 제보).
     이제 원본을 그대로 쓴다. 원본이 아주 큰 사진(긴 변 2400px 초과 — 폰 카메라 12MP 급)만
     2000px 로 한 번 줄인 사본을 만들어 두고 그 사본을 쓴다. 종이 위에서는 2000px 이면
     가장 크게(300%) 확대해도 원본 픽셀이 남고, 그 주 사진을 한꺼번에 펼쳐도 폰 메모리가 버틴다. */
  const SCREEN_PHOTO_KEEP = 2400;      // 원본이 이 이하면 다시 담지 않고 원본 그대로 쓴다
  const SCREEN_PHOTO_MAX = 2000;       // 이보다 긴 원본만 이 크기로 줄인 사본을 만든다
  const screenPhotoCache = new Map();  // id → { src, blob } — 같은 원본이면 다시 만들지 않는다
  const screenPhotoJobs = new Map();   // id → Promise (만드는 중 — 같은 사진을 두 번 만들지 않는다)
  async function screenPhotoBlob(rec) {
    if (!rec) return null;
    const src = rec.blob || rec.thumb;
    if (!src) return null;
    const long = Math.max(Number(rec.w) || 0, Number(rec.h) || 0);
    if (long && long <= SCREEN_PHOTO_KEEP) return src;        // 원본이 이미 충분히 선명하다
    const hit = screenPhotoCache.get(rec.id);
    if (hit && hit.src === src && hit.blob) return hit.blob;
    // 지난번에 만들어 둔 사본 — 단, 썸네일만 한 사본은 예전 버그(v1.7.5 이하: 사본 만들기에
    // 실패하면 썸네일을 사본으로 저장해 사진이 계속 희미하게 보였다)로 잘못 담긴 것이니 버린다 (v1.7.6)
    if (rec.screen && rec.screen.size > (rec.thumb ? rec.thumb.size * 2 : 0)) {
      screenPhotoCache.set(rec.id, { src, blob: rec.screen });
      return rec.screen;
    }
    if (screenPhotoJobs.has(rec.id)) return screenPhotoJobs.get(rec.id);
    const job = (async () => {
      let out = null;
      try {
        const { img, url } = await loadImage(src);
        const nw = img.naturalWidth || rec.w || 0, nh = img.naturalHeight || rec.h || 0;
        if (nw && nh && Math.max(nw, nh) > SCREEN_PHOTO_MAX) {
          const c = document.createElement('canvas');
          drawTo(c, img, SCREEN_PHOTO_MAX);
          out = await canvasBlob(c, PHOTO_QUALITY);
          c.width = 0; c.height = 0;
        }
        try { img.src = ''; } catch (e) { /* 무시 */ }
        URL.revokeObjectURL(url);
      } catch (e) { out = null; }
      // 못 줄였으면 썸네일이 아니라 원본을 쓴다 — 썸네일을 사본으로 저장하면
      // 그 사진이 영영 희미하게 보인다 (v1.7.6, 자르기 직후 메모리 부족 때 실제로 발생)
      if (!out) return src;
      screenPhotoCache.set(rec.id, { src, blob: out });
      if (out !== src) {
        // 다음에 열 때 다시 만들지 않게 사본을 사진 기록에 함께 담아 둔다 (원본이 그대로일 때만)
        getPhoto(rec.id).then(fresh => {
          if (fresh && fresh.blob === rec.blob) { fresh.screen = out; return putPhoto(fresh); }
        }).catch(() => { /* 저장 실패해도 화면은 선명하다 */ });
      }
      return out;
    })().finally(() => { screenPhotoJobs.delete(rec.id); });
    screenPhotoJobs.set(rec.id, job);
    return job;
  }
  /** 사진 주소 — true(또는 'thumb') 목록용 240px · 'screen' 종이·큰 그림용 선명한 사본 · 그 밖엔 원본 */
  async function photoUrl(id, kind) {
    const thumb = kind === true || kind === 'thumb';
    const screen = kind === 'screen';
    const key = id + (thumb ? ':t' : (screen ? ':s' : ''));
    if (urlCache.has(key)) return urlCache.get(key);
    const rec = await getPhoto(id);
    if (!rec) return '';
    const b = thumb ? (rec.thumb || rec.blob) : (screen ? await screenPhotoBlob(rec) : rec.blob);
    if (!b) return '';
    const u = URL.createObjectURL(b);
    urlCache.set(key, u);
    return u;
  }

  /* ---------------- 상태 ---------------- */
  const state = {
    weekStart: weekStartOfDate(new Date()),
    weekMode: 'diary',          // 'diary' | 'list' — 주간 탭은 다이어리 보기가 기본
    weekZoom: 1,                // 다이어리 보기 확대 배율 (1 = 화면 폭 맞춤)
    photoMode: false,           // 사진 배치 모드 (v1.1.8) — 날짜 칸 사진을 끌어 옮긴다
    penMode: false,             // ✍️ 손글씨 모드 (v1.5.7) — 칸을 누르면 그 칸에 쓰고 그린다
    photoPrep: false,           // 네이티브가 고른 사진을 줄이는 중 (v1.1.9)
    photoSel: null,             // 고른 사진 { date, pid }
    weekDays: null,             // 지금 그린 주의 날짜별 기록 (사진 배치 저장용)
    pdfMonth: 0,                // 한 달 PDF에서 고른 달 (0 이면 보고 있는 화면의 달)
    diaryPage: 'week',          // 다이어리 보기 지금 장 — 'week' | 'memo'
    diaryMonth: '',             // 메모 장이면 그 달 (YYYY-MM)
    diaryMemo: null,            // 메모 장의 월별 메모 기록 { month, rec } — 사진 배치용 (v1.2.1)

    memoMonth: memoMonthKey(new Date()),
    monthFirst: memoMonthKey(new Date()),   // 월간 달력이 보여 주는 달 (YYYY-MM) — v1.6.0
    view: 'week',
    prevView: 'week',
    day: todayStr(),
    dayData: null,
    memo: { rec: null, sel: null, selAt: 0, legacy: null, photoMode: false },
    lightbox: { list: [], idx: 0 }
  };

  /* ---------------- 사진 자르기 (v1.1.8) ----------------
     일간 사진·월별 메모 사진·종이 다이어리 사진 어디서든 [✂️ 자르기]로 열린다.
     자른 결과는 저장된 원본(긴 변 1080px) 그대로의 해상도로 JPEG 에 다시 담고,
     사진 비율(w/h)이 바뀌므로 날짜 칸 사진 배치·메모 상자·PDF 에도 바로 반영된다. */
  const CROP_RATIOS = { free: 0, '1:1': 1, '4:3': 4 / 3, '16:9': 16 / 9, '3:4': 3 / 4 };
  let cropState = null;
  let cropUrl = '';

  function paintCropBox() {
    const box = $('#cropBox');
    if (!box || !cropState) return;
    const b = cropState.box;
    box.style.left = b.x.toFixed(2) + '%';
    box.style.top = b.y.toFixed(2) + '%';
    box.style.width = b.w.toFixed(2) + '%';
    box.style.height = b.h.toFixed(2) + '%';
  }
  function cropSetRatio(name) {
    if (!cropState) return;
    cropState.ratio = name;
    $$('#cropRatios .mini-btn[data-ratio]').forEach(b => b.classList.toggle('on', b.dataset.ratio === name));
    const r = CROP_RATIOS[name] || 0;
    if (!r) return;
    const stage = $('#cropStage');
    const sw = stage.clientWidth, sh = stage.clientHeight;
    if (!sw || !sh) return;
    let w = sw, h = w / r;
    if (h > sh) { h = sh; w = h * r; }
    cropState.box = { x: (sw - w) / 2 / sw * 100, y: (sh - h) / 2 / sh * 100, w: w / sw * 100, h: h / sh * 100 };
    paintCropBox();
  }
  function cropResetBox() {
    if (!cropState) return;
    cropState.ratio = 'free';
    cropState.box = { x: 0, y: 0, w: 100, h: 100 };
    $$('#cropRatios .mini-btn[data-ratio]').forEach(b => b.classList.toggle('on', b.dataset.ratio === 'free'));
    paintCropBox();
  }
  function closeCropModal() {
    $('#cropModal').classList.add('hidden');
    cropState = null;
    if (cropUrl) { URL.revokeObjectURL(cropUrl); cropUrl = ''; }
    const img = $('#cropImg');
    if (img) img.removeAttribute('src');
  }
  /** 사진 한 장을 자르기 창으로 연다 */
  async function openCropModal(pid) {
    const rec = await getPhoto(pid);
    if (!rec || !rec.blob) { toast('사진을 찾지 못했습니다', 2600); return null; }
    if (cropUrl) { URL.revokeObjectURL(cropUrl); cropUrl = ''; }
    cropUrl = URL.createObjectURL(rec.blob);
    $('#cropModal').classList.remove('hidden');
    const img = $('#cropImg'), stage = $('#cropStage');
    img.src = cropUrl;
    await new Promise(res => {
      if (img.complete && img.naturalWidth) return res();
      img.onload = () => res();
      img.onerror = () => res();
    });
    const nw = img.naturalWidth || rec.w || 1, nh = img.naturalHeight || rec.h || 1;
    const sheet = $('#cropModal .crop-sheet');
    const avail = Math.max(180, (sheet ? sheet.clientWidth : 380) - 36);
    const maxH = Math.max(180, Math.round(window.innerHeight * 0.42));
    const scale = Math.min(avail / nw, maxH / nh);
    const w = Math.max(60, Math.round(nw * scale)), h = Math.max(60, Math.round(nh * scale));
    stage.style.width = w + 'px';
    stage.style.height = h + 'px';
    img.style.width = w + 'px';
    img.style.height = h + 'px';
    cropState = { pid, nw, nh, box: { x: 0, y: 0, w: 100, h: 100 }, ratio: 'free' };
    cropResetBox();
    const note = $('#cropNote');
    if (note) note.textContent = `원본 ${nw}×${nh} · 상자를 끌어 옮기고, 모서리를 끌어 자를 범위를 정하세요.`;
    return { w, h, nw, nh };
  }
  /** 자르기 상자 — 끌어서 옮기기, 모서리 네 곳으로 크기 조절 (비율 고정 지원) */
  function bindCropDrag() {
    const box = $('#cropBox');
    if (!box || box.dataset.bound === '1') return;
    box.dataset.bound = '1';
    box.addEventListener('pointerdown', ev => {
      if (!cropState) return;
      if (ev.button !== undefined && ev.button !== 0) return;
      const handle = ev.target.closest ? ev.target.closest('.cb-h') : null;
      ev.preventDefault();
      ev.stopPropagation();
      const stage = $('#cropStage');
      const sw = stage.clientWidth, sh = stage.clientHeight;
      if (!sw || !sh) return;
      const sx = ev.clientX, sy = ev.clientY;
      const st = Object.assign({}, cropState.box);
      const ratio = CROP_RATIOS[cropState.ratio] || 0;
      const applyRatio = b => {
        if (!ratio) return b;
        const wPct = b.w;
        let hPct = (wPct / 100 * sw / ratio) / sh * 100;
        if (handle && handle.dataset.h.indexOf('n') >= 0) {
          const bottom = b.y + b.h;
          b.y = Math.max(0, bottom - hPct);
          hPct = bottom - b.y;
        } else if (handle && handle.dataset.h.indexOf('s') >= 0) {
          hPct = Math.min(hPct, 100 - b.y);
        } else {
          b.y = clampNum(b.y, 0, Math.max(0, 100 - hPct));
          hPct = Math.min(hPct, 100 - b.y);
        }
        b.h = hPct;
        if (b.x + b.w > 100) b.x = Math.max(0, 100 - b.w);
        return b;
      };
      const onMove = e => {
        const dx = (e.clientX - sx) / sw * 100, dy = (e.clientY - sy) / sh * 100;
        const b = Object.assign({}, st);
        if (!handle) {
          b.x = clampNum(st.x + dx, 0, Math.max(0, 100 - st.w));
          b.y = clampNum(st.y + dy, 0, Math.max(0, 100 - st.h));
        } else {
          let x1 = st.x, y1 = st.y, x2 = st.x + st.w, y2 = st.y + st.h;
          const dir = handle.dataset.h;
          if (dir.indexOf('w') >= 0) x1 = clampNum(st.x + dx, 0, x2 - 4);
          if (dir.indexOf('e') >= 0) x2 = clampNum(st.x + st.w + dx, x1 + 4, 100);
          if (dir.indexOf('n') >= 0) y1 = clampNum(st.y + dy, 0, y2 - 4);
          if (dir.indexOf('s') >= 0) y2 = clampNum(st.y + st.h + dy, y1 + 4, 100);
          b.x = x1; b.y = y1; b.w = x2 - x1; b.h = y2 - y1;
        }
        cropState.box = applyRatio(b);
        paintCropBox();
      };
      const up = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', up);
        window.removeEventListener('pointercancel', up);
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', up);
      window.addEventListener('pointercancel', up);
    });
  }
  /** 자른 결과를 사진에 다시 담는다 (v1.7.8)
      · 자른 영역의 실제 픽셀을 createImageBitmap(원본 파일)에서 바로 뜬다 (v1.7.6 유지)
      · 용량 최적화가 켜져 있고 자른 결과가 긴 변 1600px 를 넘을 때만 비율 유지로 1600px 로 줄인다.
        1600px 이내면 다시 줄이지 않고 화질 0.95 로 담아, 한 번 최적화된 사진을 자를 때
        또 압축해 뭉개지지 않게 한다 (v1.7.6 자르기 화질 유지). */
  async function applyCrop() {
    if (!cropState) return null;
    const c = cropState;
    const img = $('#cropImg');
    const shot = photoSaveSpec('day');
    const sx = Math.max(0, Math.round(c.box.x / 100 * c.nw));
    const sy = Math.max(0, Math.round(c.box.y / 100 * c.nh));
    const cw = Math.max(8, Math.min(Math.round(c.box.w / 100 * c.nw), c.nw - sx));
    const ch = Math.max(8, Math.min(Math.round(c.box.h / 100 * c.nh), c.nh - sy));
    const cropLimit = shot.cropMaxSide || 0;
    const longCrop = Math.max(cw, ch);
    const shrunk = cropLimit > 0 && longCrop > cropLimit;
    const cwOut = shrunk ? Math.max(1, Math.round(cw * cropLimit / longCrop)) : cw;
    const chOut = shrunk ? Math.max(1, Math.round(ch * cropLimit / longCrop)) : ch;
    const src = await getPhoto(c.pid);
    // 화면에 작게 떠 있는 <img>가 아니라 원본 파일에서 바로 뜬다 — 폰 웹뷰가 화면용으로
    // 줄여 디코드한 그림을 자르면 결과가 희미해질 수 있다 (v1.7.6)
    let bmp = null;
    try { if (src && src.blob && window.createImageBitmap) bmp = await createImageBitmap(src.blob); } catch (e) { bmp = null; }
    const canvas = document.createElement('canvas');
    canvas.width = cwOut;
    canvas.height = chOut;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, cwOut, chOut);
    ctx.drawImage(bmp || img, sx, sy, cw, ch, 0, 0, cwOut, chOut);
    if (bmp && bmp.close) bmp.close();
    // 1600px 로 줄인 경우만 0.88, 그 밖에는 화질 0.95 — 자른 픽셀을 다시 뭉개지 않는다
    const quality = shrunk ? 0.88 : PHOTO_QUALITY;
    // 썸네일은 자른 캔버스에서 바로 뽑는다 — 저장된 사진을 다시 읽어 디코드하지 않아 빠르다 (v1.2.3)
    const thumbCanvas = document.createElement('canvas');
    drawTo(thumbCanvas, canvas, 240);
    const [blob, thumb] = await Promise.all([canvasBlob(canvas, quality), canvasBlob(thumbCanvas, 0.7)]);
    canvas.width = 0; canvas.height = 0;               // 큰 캔버스 메모리를 바로 놓아 준다 (v1.7.6)
    thumbCanvas.width = 0; thumbCanvas.height = 0;
    if (!blob) { toast('자르지 못했습니다', 2600); return null; }
    const rec = src || await getPhoto(c.pid);
    if (!rec) { toast('사진을 찾지 못했습니다', 2600); return null; }
    rec.blob = blob;
    rec.thumb = thumb;
    rec.w = cwOut;
    rec.h = chOut;
    rec.ts = Date.now();
    delete rec.screen;                       // 원본이 바뀌었으니 예전 선명한 사본은 버린다 (v1.3.12)
    screenPhotoCache.delete(c.pid);
    await putPhoto(rec);
    await syncPhotoDims(c.pid, cwOut, chOut);
    closeCropModal();
    revokeAll();
    toast(`사진을 ${cwOut}×${chOut}로 잘랐습니다`, 3000);
    if (!$('#lightbox').classList.contains('hidden')) await paintLightbox();
    const view = state.view;
    if (view === 'memo') await renderMemo();
    else if (view === 'week') await renderWeek();
    else { state.dayData = await getDay(state.day); await renderDay(); }
    return { w: cwOut, h: chOut };
  }
  /** 사진을 다시 잘라 비율이 바뀌면 그 사진을 쓰는 모든 기록의 크기 정보를 맞춘다 */
  async function syncPhotoDims(pid, w, h) {
    const ar = (w > 0 && h > 0) ? w / h : 0.75;
    try {
      for (const d of await getAllDays()) {
        let hit = false;
        (d.photos || []).forEach(p => {
          if (p.id !== pid) return;
          p.w = w; p.h = h; hit = true;
          // 종이 다이어리 자유 배치 — 상자 높이도 새 비율로 다시 계산한다 (v1.2.0 · v1.3.2)
          if (p.layout) {
            const L = photoLayoutOf(p);
            const ratio = freeLayerRatio(pid);
            if (L && L.u === 'w') {
              p.layout = { x: Number(L.x.toFixed(2)), y: Number(L.y.toFixed(2)),
                w: Number(L.w.toFixed(2)), h: Number((L.w / ar).toFixed(2)), u: 'w' };
            } else if (L && ratio) {
              L.h = clampNum(L.w * ratio / ar, 1, 100);
              L.y = clampNum(L.y, 0, Math.max(0, 100 - L.h));
              p.layout = { x: Number(L.x.toFixed(2)), y: Number(L.y.toFixed(2)),
                w: Number(L.w.toFixed(2)), h: Number(L.h.toFixed(2)) };
            }
          }
        });
        ((d.account && d.account.photos) || []).forEach(p => { if (p.id === pid) { p.w = w; p.h = h; hit = true; } });
        ((d.weekMemo && d.weekMemo.photos) || []).forEach(p => {
          if (p.id !== pid) return;
          p.w = w; p.h = h; hit = true;
          if (p.layout) p.layout = Object.assign({}, p.layout, { h: Number((Number(p.layout.w) / ar).toFixed(2)), u: 'w' });
        });
        if (hit) await putDay(d);
      }
      for (const m of await getAllMemos()) {
        let hit = false;
        (m.items || []).forEach(it => {
          if (it.photoId !== pid) return;
          it.ar = ar;
          fitMemoPhotoBox(it);              // 월별 메모 상자도 새 비율에 꼭 맞춘다
          it.y = clampNum(it.y, 0, Math.max(0, 100 - it.h));
          hit = true;
        });
        if (hit) await putMemo(m);
      }
      for (const m of await getAllMonths()) {
        let hit = false;
        (m.items || []).forEach(it => (it.photos || []).forEach(p => { if (p.id === pid) { p.w = w; p.h = h; hit = true; } }));
        if (hit) await putMonth(m);
      }
    } catch (e) { /* 크기 정보 갱신 실패는 다음 그리기에서 원래대로 보인다 */ }
  }

  /** 그 사진이 놓인 날짜 칸(레이어)의 가로/세로 비율 — 화면에 있으면 그 값을, 없으면 마지막으로 잰 값을 쓴다 */
  function freeLayerRatio(pid) {
    try {
      const el = document.querySelector(`#wdPage .wd-ph.ph-free[data-pid="${pid}"]`);
      const box = el && el.closest ? el.closest('.wd-phlayer') : null;
      const r = box ? box.getBoundingClientRect() : null;
      if (r && r.width && r.height) {
        state.wdLayerRatio = r.width / r.height;
        return state.wdLayerRatio;
      }
    } catch (e) { /* 무시 */ }
    return state.wdLayerRatio || 0;
  }

  /* ---------------- 화면 전환 ---------------- */
  function updateHeader() {
    const t = $('#viewTitle'), r = $('#viewRange');
    // v1.4.1 — 화면과 탭을 하나로: ○월 메모 장이면 상단도 ‘월별 메모’가 켜진다
    const tabView = (state.view === 'week' && state.weekMode === 'diary' && state.diaryPage === 'memo')
      ? 'memo' : state.view;
    $$('.tab').forEach(b => b.classList.toggle('on', b.dataset.view === tabView));
    if (state.view === 'week' && state.weekMode === 'diary' && state.diaryPage === 'memo') {
      const ym = memoYearMonth(state.diaryMonth || memoMonthKey(new Date()));
      t.textContent = `${ym.year}년 ${ym.month}월 메모`;
      r.textContent = '월별 메모 · 가로 A4 다이어리 장';
      document.title = '누룽지 다이어리 · ' + t.textContent;
      return;
    }
    if (state.view === 'week') {
      t.textContent = weekTitleOf(state.weekStart);
      // v1.4.1 — 목록 보기도 다이어리 보기와 같은 일~토 주로 보여 준다 (두 화면의 날짜가 어긋나지 않게)
      r.textContent = rangeLabel(weekFirstDay(state.weekStart)) + ' (일~토)';
    } else if (state.view === 'month') {
      const first = monthFirstOf(state.monthFirst);
      const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
      t.textContent = `${first.getFullYear()}년 ${first.getMonth() + 1}월`;
      r.textContent = `${first.getMonth() + 1}.1 – ${first.getMonth() + 1}.${last.getDate()} (일~토)` +
        (state.monthFirst === monthKeyOf(new Date()) ? ' · 이번 달' : '');
    } else if (state.view === 'memo') {
      const ym = memoYearMonth(state.memoMonth);
      t.textContent = `${ym.year}년 ${ym.month}월 메모`;
      r.textContent = `관리비 · 급여 · 자산 캡처 자유 배치`;
    } else {
      const d = parseYmd(state.day);
      t.textContent = `${d.getMonth() + 1}월 ${d.getDate()}일 ${WEEKDAYS[d.getDay()]}요일`;
      r.textContent = weekTitleOf(weekStartOfDate(d)) + (state.day === todayStr() ? ' · 오늘' : '');
    }
    document.title = '누룽지 다이어리 · ' + t.textContent;
  }
  function setView(view, opts) {
    opts = opts || {};
    if (state.view !== view && !opts.silent) state.prevView = state.view;
    state.view = view;
    const diary = view === 'week' && state.weekMode === 'diary';
    // v1.4.1 — ○월 메모 장에서는 주간 도구(다이어리/목록·확대·사진 배치)를 보이지 않는다
    const onMemoSheet = diary && state.diaryPage === 'memo';
    if (!diary && state.photoMode) setPhotoMode(false);
    if (!diary && state.penMode) setPenMode(false);
    if (view !== 'memo' && state.memo.photoMode) setMemoPhotoMode(false);   // 월별 메모를 떠나면 종이 보기로 돌아간다 (v1.2.2)
    $('#weekBar').classList.toggle('hidden', view !== 'week' || onMemoSheet);
    $('#weekView').classList.toggle('hidden', view !== 'week' || diary);
    $('#weekDiary').classList.toggle('hidden', !diary);
    $('#weekZoom').classList.toggle('hidden', !diary || onMemoSheet);
    $('#weekFoot').classList.toggle('hidden', view !== 'week' || diary);
    $('#memoView').classList.toggle('hidden', view !== 'memo');
    $('#monthView').classList.toggle('hidden', view !== 'month');
    $('#dayView').classList.toggle('hidden', view !== 'day');
    $('#dayView').setAttribute('aria-hidden', view !== 'day' ? 'true' : 'false');
    const views = $('#views');
    if (views) views.scrollTop = 0;
    updateHeader();
    if (view === 'week') return renderWeek();
    if (view === 'memo') return renderMemo();
    if (view === 'month') return renderMonth();
    return renderDay();
  }

  /* ---------------- 주간 화면 ---------------- */
  async function renderWeek() {
    if (state.weekMode === 'diary') return renderWeekDiary();
    revokeAll();
    // v1.4.1 — 다이어리 보기(일~토)와 같은 7일을 같은 순서로 보여 준다.
    //   예전엔 목록만 월~일이라 위 날짜 범위(11.30 – 12.6)가 다이어리 보기(11.29 – 12.5)와 어긋났다.
    const start = weekFirstDay(state.weekStart);
    const sun = addDays(start, 6);
    const days = await getDaysRange(ymd(start), ymd(sun));
    const host = $('#weekView');
    host.innerHTML = '';
    const tstr = todayStr();
    let recorded = 0, photos = 0, scheds = 0, medsDone = 0;

    for (let i = 0; i < 7; i++) {
      const date = addDays(start, i);
      const ds = ymd(date);
      const day = days[ds] || emptyDay(ds);
      const hasData = dayHasData(day);
      if (hasData) recorded++;
      photos += (day.photos || []).length;
      scheds += (day.schedules || []).length;
      medsDone += day.meds.done ? 1 : 0;
      host.appendChild(await buildDayCard(day, date, ds === tstr, hasData));
    }

    $('#weekFoot').innerHTML = `${recorded}일 기록 · 일정 ${scheds}개 · 약 복용 ${medsDone}일 · 사진 ${photos}장` +
      (settings.lastBackupAt ? ` · 드라이브 백업 ${fmtAgo(settings.lastBackupAt)}` : '') +
      `<br>카드를 누르면 그날 상세로 들어갑니다.`;
    updateHeader();
  }
  function dayHasData(day) {
    return !!(day.memo || day.schedules.length || journalOf(day).length || day.photos.length || day.weather || day.shift || moodKeysOf(day).length
      || day.meals.breakfast || day.meals.lunch || day.meals.dinner || day.meals.snack
      || day.meds.done || day.meds.note
      || evChargeOf(day) > 0
      || day.account.amount || day.account.pension || day.account.isa || day.account.index || day.account.note || day.account.photos.length);
  }

  async function buildDayCard(day, date, isToday, hasData) {
    const wd = date.getDay();
    const btn = document.createElement('button');
    btn.className = 'day-card' + (isToday ? ' today' : '') + (hasData ? '' : ' empty');
    btn.dataset.date = day.date;

    const wcls = wd === 0 ? ' sun' : (wd === 6 ? ' sat' : '');
    const badge = (dayFieldsOn('shift') && day.shift && SHIFTS[day.shift]) ? `<span class="badge ${SHIFTS[day.shift].cls}">${SHIFTS[day.shift].label}</span>` : '';
    const weatherOpt = dayFieldsOn('weather') ? WEATHERS.find(w => w.k === day.weather) : null;
    const wIco = weatherOpt ? `<span class="w-ico" title="${weatherOpt.label}">${weatherOpt.e}</span>` : '';
    const temp = day.temp ? `<span class="badge other">${esc(day.temp)}</span>` : '';
    const medLabel = dayFieldsOn('meds') ? medTakenLabel(day.meds) : '';
    const medBadge = medLabel ? `<span class="badge med">💊 ${medLabel}</span>` : '';
    // 기분 배지 — 여럿이면 앞의 3개까지 이름과 함께, 나머지는 +n (v1.3.6)
    const moods = dayFieldsOn('mood') ? moodOpts(day) : [];
    const moodBadge = moods.length
      ? moods.slice(0, 3).map(m => `<span class="badge mood" title="${m.label}">${m.e} ${m.label}</span>`).join('') +
        (moods.length > 3 ? `<span class="badge mood" title="${esc(moodTitle(day))}">+${moods.length - 3}</span>` : '')
      : '';
  // ⚡ 전기차 충전 — 그날 금액, 말일이면 그 달 합계
  const evSum = (dayFieldsOn('ev') && isMonthEnd(day.date)) ? await evMonthSum(date.getFullYear(), date.getMonth() + 1) : null;
  const evBadge = dayFieldsOn('ev') ? evHeadBadge(day, 'dc', evSum) : '';

    let body = '';

    // 스케줄 — 잘리지 않고 그대로 읽히게
    const list = dayFieldsOn('schedule') ? (day.schedules || []).slice().sort((a, b) => (a.time || '').localeCompare(b.time || '')) : [];
    if (list.length) {
      const show = list.slice(0, 5).map(s => `
        <div class="dc-sched-line${s.done ? ' done' : ''}">
          ${s.time ? `<span class="t">${esc(s.time)}</span>` : ''}
          <span class="n">${esc(s.title)}</span>
        </div>`).join('');
      const more = list.length > 5 ? `<div class="dc-sched-line more">+${list.length - 5}개 더</div>` : '';
      body += `<div class="dc-sec">${show}${more}</div>`;
    }

    // 📔 일일일지 (v1.5.9)
    if (dayFieldsOn('journal')) {
      const all = journalOf(day);
      if (all.length) {
        body += `<div class="dc-sec">` + all.slice(0, 4).map(j => `<div class="dc-sched-line">${j.time ? `<span class="t">${esc(j.time)}</span>` : ''}<span class="n">${esc(journalLineText(j))}</span></div>`).join('') +
          (all.length > 4 ? `<div class="dc-sched-line more">+${all.length - 4}개 더</div>` : '') + `</div>`;
      }
    }

    // 하루 일과 메모 (전문)
    if (dayFieldsOn('memo') && day.memo) body += `<div class="dc-memo">${esc(day.memo.trim())}</div>`;

    // 식단 (점심·저녁)
    const mealLines = dayFieldsOn('meals') ? MEALS.filter(([k]) => day.meals[k])
      .map(([k, l]) => `<div class="dc-meal"><b>${l}</b> ${esc(day.meals[k])}</div>`).join('') : '';
    if (mealLines) body += `<div class="dc-sec">${mealLines}</div>`;

    // 약 메모
    if (dayFieldsOn('meds') && day.meds.note) body += `<div class="dc-meal">💊 ${esc(day.meds.note)}</div>`;

    // 사진
    if (dayFieldsOn('photos') && (day.photos || []).length) {
      const ids = day.photos.slice(0, 4).map(p => p.id);
      const urls = await Promise.all(ids.map(id => photoUrl(id, true)));
      body += `<div class="dc-photos">` + urls.map((u, idx) => u
        ? `<img class="dc-photo" src="${u}" data-pid="${esc(ids[idx])}" alt="">` : '').join('') +
        (day.photos.length > 4 ? `<div class="dc-photo-more">+${day.photos.length - 4}</div>` : '') + `</div>`;
    }

    if (!hasData) body += `<div class="dc-nodata">${isToday ? '오늘의 기록을 남겨 보세요' : '기록 없음'}</div>`;

    btn.innerHTML = `
      <div class="dc-head">
        <div class="dc-date">
          <span class="dc-md">${date.getMonth() + 1}.${pad(date.getDate())}</span>
          <span class="dc-wd${wcls}">(${WEEKDAYS[wd]})</span>
          ${isToday ? '<span class="dc-today-dot"></span>' : ''}
        </div>
        <div class="dc-badges">${badge}${wIco}${moodBadge}${medBadge}${evBadge}${temp}</div>
      </div>
      <div class="dc-main">
        ${body}
      </div>`;
    btn.addEventListener('click', () => openDay(day.date));
    return btn;
  }

  function fmtAgo(ts) {
    const d = Math.floor((Date.now() - ts) / 60000);
    if (d < 1) return '방금';
    if (d < 60) return d + '분 전';
    const h = Math.floor(d / 60);
    if (h < 24) return h + '시간 전';
    return Math.floor(h / 24) + '일 전';
  }

  /* ---------------- 주간 다이어리 보기 (굿노트 스타일) ----------------
     백업 PDF의 주간 장과 같은 4열 × 2행이다. 왼쪽 위 MEMO 칸 아래에 그 주의
     자금현황을 모아 두고, 이어서 일~토 7칸을 한눈에 본다. 날짜 칸을 누르면
     그날 [일간] 편집으로 넘어간다. 맨 아래 자금현황(💰 …) 줄까지만 보여 주고
     그 아래에 다른 내용은 두지 않는다. */
  /* v1.4.0 — 종이는 늘 읽을 수 있는 폭(WD_PAPER_W = 900px)으로 펼쳐 두고 좌우로 밀어 본다.
     100% 가 그 폭이고, 한눈에 보려면 － 로 70%·50% 까지 줄일 수 있다. */
  const WEEK_ZOOMS = [0.5, 0.7, 1, 1.35, 1.7, 2.1, 2.6];
  const WEEK_ZOOM_MIN = 0.5, WEEK_ZOOM_MAX = 3;

  /** 주간 다이어리 장의 머리줄 월 탭 (1~12 + memo) — 실제 다이어리 색인처럼 눌러서 넘긴다 */
  function wdMonthTabs(activeMonth, memoPage) {
    let s = '<div class="wd-tabs">';
    for (let m = 1; m <= 12; m++) {
      s += `<button type="button" class="wd-tab${(!memoPage && m === activeMonth) ? ' on' : ''}" data-m="${m}"` +
        ` aria-label="${m}월 주간으로">${m}</button>`;
    }
    s += `<button type="button" class="wd-tab memo${memoPage ? ' on' : ''}" data-m="memo"` +
      ` aria-label="${activeMonth}월 월별 메모로">memo</button></div>`;
    return s;
  }
  /** 일~토 주 — 앱의 주(월요일 시작)에서 일요일로 물러나 굿노트 주간 장과 맞춘다 */
  function diaryWeekOf(start) {
    const year = addDays(start, 4).getFullYear();
    const weeks = weeksOfYear(year);
    const found = weeks.find(w => ymd(w.start) === ymd(start));
    let no = found ? found.no : Math.round((start - weeks[0].start) / 604800000) + 1;
    no = Math.max(1, Math.min(52, no));
    return { year, no, start: new Date(start.getTime()), end: addDays(start, 6) };
  }
  /** 날짜마다 ‘그 전에 마지막으로 남긴 계좌 기록’ — 전일 대비 증감을 칸 안에 같이 적는다
      (v1.3.11 — 합계만이 아니라 그날의 퇴직연금·ISA 금액도 비교하려고 기록을 그대로 넘긴다) */
  async function prevTotalsFor(dates) {
    const rows = (await getAllDays()).filter(d => accountTotal(d) !== null)
      .sort((a, b) => a.date.localeCompare(b.date));
    const out = {};
    let i = 0, last = null;
    for (const ds of dates) {
      while (i < rows.length && rows[i].date < ds) { last = rows[i]; i++; }
      out[ds] = last;
    }
    return out;
  }
  /** 그날 칸의 머리 — 날짜·요일·근무조·날씨·기분 (+ 말일이면 ⚡ 그달 충전 합계) */
  function wdDayHead(day, d, wd, evSum) {
    const sh = dayFieldsOn('shift') && day.shift && SHIFTS[day.shift]
      ? `<span class="wd-sh ${SHIFTS[day.shift].cls}">${SHIFTS[day.shift].short}</span>` : '';
    const we = dayFieldsOn('weather') ? WEATHERS.find(w => w.k === day.weather) : null;
    const mo = dayFieldsOn('mood') ? moodEmojis(day, 3) : '';
    // 💊 약 복용은 일정란 대신 머리줄에 작은 배지로 (v1.3.0)
    const med = dayFieldsOn('meds') && day.meds && day.meds.done
      ? `<span class="wd-med" title="약 복용${day.meds.time ? ' ' + esc(day.meds.time) : ''}">💊</span>` : '';
    return `<div class="wd-dhead">
        <span class="wd-ddate">${mmd(d)}</span>
        <span class="wd-dwd${wd === 0 ? ' sun' : (wd === 6 ? ' sat' : '')}">${WEEKDAYS[wd]}</span>
        ${sh}${we ? `<span class="wd-w">${we.e}</span>` : ''}${mo ? `<span class="wd-mood" title="${esc(moodTitle(day))}">${mo}</span>` : ''}
        ${med}${dayFieldsOn('ev') ? evHeadBadge(day, 'wd', evSum) : ''}
      </div>`;
  }
  /** 주간 장 왼쪽 위 MEMO 칸 — 칸을 눌러 바로 글을 쓰고, ＋ 사진으로 사진을 붙인다 (v1.4.0)
      화면(wd-)은 입력칸(textarea)+사진 레이어, PDF(yw-)는 같은 글·사진을 종이에 찍는다.
      v1.5.3 — 날짜 칸과 똑같은 스케치북이다. 사진 레이어가 글 입력칸까지 덮는 MEMO 칸 본문
      전체에 깔려(전용 사진 영역 없음) 사진을 글 위·옆·아래 어디든 놓을 수 있고, 자리·크기는
      날짜 칸과 같은 ‘칸 폭 기준’ 좌표로 저장되어 화면·확대·PDF 가 같은 자리에 찍는다.
      v1.5.4 — 일반 모드(사진 배치 OFF)에서 사진이 글자를 가로채지 않는다.
        · 사진은 글 입력칸 아래 레이어에 깔려 글자가 늘 위에 선명하게 보인다(사진 위에 글자가 읽힌다)
        · 사진은 pointer-events:none 이라 사진 위를 눌러도 그 자리에서 글을 고친다
        · 크게 보기는 사진 우상단의 작은 🔍 로만 연다 (사진 배치 ON 이면 🔍 는 숨고 사진을 직접 끈다)
      연말·연초 경계 — 메모가 담긴 일요일 기록은 넘겨받은 범위(days)에 없어도 날짜 키로 직접 찾는다. */
  async function weekMemoCellHtml(wk, days, prefix, urlFn) {
    const ds = ymd(wk.start);
    // v1.5.4 — 한 달·1년 PDF 는 그 달/해의 날만 읽어 오므로, 12월 마지막 주처럼 일요일이
    //   범위 밖으로 걸친 주는 메모가 통째로 빠졌다. 날짜 키(weekMemo)로 한 번 더 찾아 채운다.
    const day = days[ds] || await getDay(ds);
    const wm = normalizeWeekMemo((day && day.weekMemo) || { note: '', photos: [] });
    const hasPhoto = (wm.photos || []).length > 0;
    const photos = hasPhoto
      ? await photoLayerHtml({ date: weekMemoKeyOf(ds), photos: wm.photos }, prefix, urlFn)
      : '';
    const hasText = !!(wm.note && String(wm.note).trim());
    const bodyCls = 'wd-wm-body' + (hasPhoto ? ' wm-has-photo' : '') + (hasText ? ' wm-has-text' : '');
    const pdfBodyCls = 'yw-wm-body' + (hasPhoto ? ' wm-has-photo' : '') + (hasText ? ' wm-has-text' : '');
    // ✍️ MEMO 칸 손글씨 (v1.5.7) — 화면·PDF 같은 canvas
    const wmDraw = drawHasInk(wm.draw) ? (drawMap.set('m:' + ds, wm.draw), drawCanvasHtml(prefix, 'm:' + ds)) : '';
    // 🔍 는 글 입력칸(z-index 2)보다 위(z-index 3)에 따로 얹는다 — 사진 위에 있어도 눌린다
    const zooms = (prefix === 'wd' && hasPhoto)
      ? `<div class="wd-wm-zooms">${wm.photos.map(p =>
          `<button type="button" class="wd-wm-zoom" data-pid="${esc(p.id)}"` +
          ` data-date="${weekMemoKeyOf(ds)}" aria-label="메모 사진 크게 보기" title="크게 보기">🔍</button>`
        ).join('')}</div>`
      : '';
    if (prefix === 'yw') {
      return `<div class="yw-cell yw-fill yw-wm">
          <div class="yw-memo-head">MEMO</div>
          <div class="yw-ruled yw-memo-body ${pdfBodyCls}">
            <div class="yw-wm-note">${esc(wm.note || '')}</div>
            ${photos}
            ${wmDraw}
          </div>
        </div>`;
    }
    return `<div class="wd-cell wd-fill wd-wm" data-week="${ds}">
        <div class="wd-memo-head"><span class="wd-wm-title">MEMO</span>
          <button type="button" class="wd-wm-add" aria-label="이번 주 메모에 사진 추가">＋ 사진</button></div>
        <div class="wd-memo-body ${bodyCls}">
          <textarea class="wd-wm-input" rows="1" maxlength="4000" spellcheck="false"
            placeholder="이번 주 메모…" aria-label="이번 주 메모">
${esc(wm.note || '')}</textarea>
          ${photos}
          ${zooms}
          ${wmDraw}
        </div>
      </div>`;
  }

  /** 주간 다이어리 한 장의 HTML — #wdPage 안에 그대로 그린다 */
  async function weekDiaryHtml(year, wk, days, prevMap) {
    const month = weekMonthOf(wk.start);
    const cells = [];
    const tstr = todayStr();
    for (let i = 0; i < 7; i++) {
      const d = addDays(wk.start, i);
      const ds = ymd(d);
      const day = days[ds] || emptyDay(ds);
      const wd = d.getDay();
      // 사진은 날짜 칸 본문(계좌 줄 위)에 백분율 좌표로 놓는다 — PDF와 같은 좌표계
      // 처음엔 썸네일로 곧바로 그리고, 원본(또는 2000px 사본)이 준비되는 대로 갈아 끼운다 (v1.3.12)
      const photos = dayFieldsOn('photos') ? await photoLayerHtml(day, 'wd', id => photoUrl(id, true)) : '';
      // ✍️ 손글씨 (v1.5.7) — 그 날 칸의 그림을 canvas 로 얹는다 (칸 위·사진 위에 잉크)
      const drawCv = (dayFieldsOn('draw') && drawHasInk(day.draw)) ? (drawMap.set('d:' + ds, day.draw), drawCanvasHtml('wd', 'd:' + ds)) : '';
      // 말일 칸에는 그 달 ⚡ 전기차 충전 합계를 머리줄에 함께 보여 준다
      const evSum = isMonthEnd(ds) ? await evMonthSum(d.getFullYear(), d.getMonth() + 1) : null;
      cells.push(`<button type="button" class="wd-cell wd-day${ds === tstr ? ' today' : ''}" data-date="${ds}"
          aria-label="${mmd(d)} ${WEEKDAYS[wd]}요일 일간 보기">
          ${wdDayHead(day, d, wd, evSum)}
          <div class="wd-dbody ruled${cellDensityClass(day)}">
            <div class="wd-darea">
              <div class="wd-dinner">
                ${dayCellInner(day, prevMap[ds], { skipAccount: true, prefix: 'wd' })}
              </div>
            </div>
            ${dayFieldsOn('account') ? accountOneLine(day, prevMap[ds], 'wd-acc-line') : ''}
            ${photos}
            ${drawCv}
          </div>
        </button>`);
    }
    return `
      ${wdMonthTabs(month, false)}
      <div class="wd-head">
        <span class="wd-mnum">${month}</span>
        <span class="wd-name">WEEKLY</span>
        <span class="wd-year">${year}</span>
        <span class="wd-range">${mmd(wk.start)} – ${mmd(wk.end)} · ${wk.no}번째 주</span>
      </div>
      <div class="wd-grid">
        ${await weekMemoCellHtml(wk, days, 'wd', id => photoUrl(id, true))}
        ${cells[0]}${cells[1]}${cells[2]}
        ${cells[3]}${cells[4]}${cells[5]}${cells[6]}
      </div>`;
  }

  async function renderWeekDiary() {
    const host = $('#wdPage');
    if (!host) return;
    if (state.diaryPage === 'memo') return renderDiaryMemo();
    if (state.photoSel && state.photoSel.kind === 'diaryMemo') state.photoSel = null;   // ○월 메모 사진 선택은 메모 장에서만
    host.style.removeProperty('width');   // 월 메모 장에서 맞춘 폭이 남아 있으면 지운다 (v1.4.1)
    const mon = state.weekStart;
    const start = weekFirstDay(mon);           // 일요일 — 목록 보기와 같은 함수
    const end = addDays(start, 6);             // 토요일
    const days = await getDaysRange(ymd(start), ymd(end));
    const dates = [];
    for (let i = 0; i < 7; i++) dates.push(ymd(addDays(start, i)));
    // 앱을 닫기 직전에 쓰던 주간 메모가 임시 사본으로 남아 있으면 기록에 되살린다 (v1.4.2)
    await recoverWeekMemoDraft(days, dates);
    const prevMap = await prevTotalsFor(dates);
    const wk = diaryWeekOf(start);
    revokeAll();
    unwatchPhotoLayers();                // 다시 그리기 전에 예전 칸 관찰을 놓는다
    penInkReset();                       // 필기 세션도 새 종이에 맞춰 비운다 (획은 이미 저장됨)
    host.dataset.week = ymd(wk.start);
    host.innerHTML = await weekDiaryHtml(wk.year, wk, days, prevMap);
    fitAccCards(host);                     // 칸 폭이 정해진 뒤 3칸 카드 글자를 맞춘다 (v1.3.11)
    state.weekDays = days;
    $$('#wdPage .wd-day').forEach(b => b.addEventListener('click', () => {
      if (state.photoMode) return;          // 사진 배치 중에는 일간으로 넘어가지 않는다
      if (state.penMode) return;            // ✍️ 필기 모드 — 종이 위에 바로 그린다 (v1.5.8)
      openDay(b.dataset.date);
    }));
    applyWeekZoom();                       // 칸 폭을 먼저 확정한 뒤에 사진을 앉힌다
    syncPhotoHeights(host);
    paintDrawCanvases(host);               // ✍️ 손글씨를 지금 칸 크기에 맞춰 그린다 (v1.5.7)
    watchPhotoLayers(host);
    // 칸에 앉힌 사진을 원본 화질로 올린다 — 준비되는 대로 같은 자리에서 갈아 끼운다 (v1.3.12)
    upgradeWeekPhotoQuality(host).catch(() => { /* 썸네일로 남아도 화면은 된다 */ });
    $$('#wdPage .wd-tab').forEach(b => b.addEventListener('click', () => { goDiaryMonth(b.dataset.m); }));
    bindWeekMemoCell();
    paintPhotoMode();
    paintPenMode();
    updateHeader();
  }

  /** MEMO 글 입력칸 높이를 쓴 줄만큼으로 맞춘다 (v1.7.7)
      칸 전체를 덮던 입력칸이 종이색 막을 사진 전체에 깔아, 엔터만 쳐도
      사진이 희미해 보였다. 이제 막은 글자 줄 뒤에만 깔린다(PDF 와 같은 모양). */
  function fitWeekMemoInput(ta) {
    if (!ta) return;
    const body = ta.closest ? ta.closest('.wd-wm-body') : null;
    if (body) body.classList.toggle('wm-has-text', !!String(ta.value || '').trim());
    ta.style.height = 'auto';
    const cap = body ? body.clientHeight : 0;
    const h = ta.scrollHeight;
    ta.style.height = (cap > 0 ? Math.min(h, cap) : h) + 'px';
  }
  /** 주간 MEMO 칸 조작 — 칸을 눌러 글쓰기, ＋ 사진으로 사진 붙이기 (v1.4.0) */
  function bindWeekMemoCell() {
    const cell = $('#wdPage .wd-wm');
    if (!cell) return;
    const key = cell.dataset.week;
    const ta = $('.wd-wm-input', cell);
    const body = $('.wd-wm-body', cell);
    if (ta) {
      fitWeekMemoInput(ta);
      ta.addEventListener('input', () => { fitWeekMemoInput(ta); scheduleWeekMemoSave(key, ta.value); });
      ta.addEventListener('blur', () => { flushWeekMemoSave(key, ta.value).catch(() => { /* 다음 입력에서 다시 */ }); });
    }
    if (body && ta) {
      // 칸의 빈 종이 자리를 눌러도 그 자리에서 바로 쓴다 (사진·버튼은 제외)
      body.addEventListener('click', ev => {
        if (state.photoMode) return;
        if (state.penMode) return;        // ✍️ 필기 모드 — 종이 위에 바로 그린다 (v1.5.8)
        const t = ev.target;
        if (!t || t === ta) return;
        if (t.closest && t.closest('.wd-ph, button, textarea')) return;
        ev.preventDefault();
        ta.focus();
        const n = ta.value.length;
        try { ta.setSelectionRange(n, n); } catch (e) { /* 무시 */ }
      });
    }
    const add = $('.wd-wm-add', cell);
    if (add) add.addEventListener('click', ev => {
      ev.preventDefault();
      ev.stopPropagation();
      pickWeekMemoPhotos(key);
    });
  }
  /** ＋ 사진 — 메모 칸에 붙일 사진 고르기 */
  function pickWeekMemoPhotos(dateKey) {
    const inp = $('#wmPhotoInput');
    if (!inp) return;
    inp.value = '';
    inp.onchange = async () => {
      const files = Array.from(inp.files || []);
      inp.value = '';
      if (!files.length) return;
      busy(true, '메모 사진을 담는 중…');
      try {
        const n = await addWeekMemoPhotos(dateKey, files);
        await renderWeekDiary();
        toast(n ? `메모에 사진 ${n}장을 넣었습니다` : '사진을 넣지 못했습니다', 2400);
      } catch (e) {
        toast('사진을 넣지 못했습니다: ' + e.message, 3200);
      } finally { busy(false); }
    };
    inp.click();
  }

  /** 지금 다이어리 장이 가리키는 달 — 주간 장은 그 주의 목요일이 속한 달 */
  function diaryWeekInfo() {
    return diaryWeekOf(weekFirstDay(state.weekStart));
  }
  function weeksOfMonth(year, month) {
    return weeksOfYear(year).filter(w => weekMonthOf(w.start) === month);
  }
  /** 그 달 메모 장으로 */
  async function goDiaryMemo(year, month) {
    state.diaryPage = 'memo';
    state.diaryMonth = `${year}-${pad(month)}`;
    state.weekMode = 'diary';            // 목록 보기에서 넘어와도 메모 장이 보이게
    paintWeekMode();
    if (state.photoMode) setPhotoMode(false);
    await setView('week', { silent: true });
  }
  /** 그 달 첫 주간 장으로 */
  async function goDiaryMonthWeeks(year, month) {
    const weeks = weeksOfMonth(year, month);
    if (!weeks.length) return;
    state.diaryPage = 'week';
    state.weekStart = addDays(weeks[0].start, 1);      // 다이어리 주는 일요일 시작 → 월요일로
    await renderWeekDiary();
  }
  /** 머리줄 월 탭(1~12·memo)을 눌렀을 때 */
  async function goDiaryMonth(m) {
    const wk = diaryWeekInfo();
    // v1.4.1 — 주간 장의 'memo' 색인은 상단 ‘월별 메모’ 화면으로 넘긴다.
    //   주간 탭 안에서 월 메모 장이 뜨면 상단 탭은 ‘주간’인데 화면은 ○월 메모가 되어 헷갈렸다(사용자 제보).
    if (m === 'memo') return openMonthMemo(wk.year, weekMonthOf(wk.start));
    return goDiaryMonthWeeks(wk.year, Number(m) || 1);
  }
  /** 그 달 월별 메모(상단 ‘월별 메모’ 화면)를 바로 연는다 */
  async function openMonthMemo(year, month) {
    state.diaryPage = 'week';
    state.memoMonth = `${year}-${pad(month)}`;
    if (state.photoMode) setPhotoMode(false);
    await setView('memo');
  }
  /** 실제 다이어리처럼 — 그 달 마지막 주 다음은 다음 달 첫 주 (v1.4.1: 월 메모 장으로 넘기지 않는다) */
  async function diaryGoNext() {
    if (state.diaryPage === 'memo') {
      const ym = memoYearMonth(state.diaryMonth);
      const d = new Date(ym.year, ym.month, 1);
      return goDiaryMonthWeeks(d.getFullYear(), d.getMonth() + 1);
    }
    // v1.7.4 — 주간 장은 늘 정확히 7일씩 넘긴다 (weeksOfYear 목록을 거치면 1월 1일이 목요일인 해에 연말 주가 건너뛰어진다)
    state.weekStart = addDays(state.weekStart, 7);
    await renderWeekDiary();
  }
  async function diaryGoPrev() {
    if (state.diaryPage === 'memo') {
      const ym = memoYearMonth(state.diaryMonth);
      const weeks = weeksOfMonth(ym.year, ym.month);
      state.diaryPage = 'week';
      if (weeks.length) state.weekStart = addDays(weeks[weeks.length - 1].start, 1);
      await renderWeekDiary();
      return;
    }
    // v1.7.4 — diaryGoNext 와 같은 이유로 목록을 거치지 않고 7일씩 되돌아간다
    state.weekStart = addDays(state.weekStart, -7);
    await renderWeekDiary();
  }

  /** 그 달 ‘○월 메모’ 종이 장 — 1년 PDF 의 결산 장과 같은 비율·같은 자리로 보여 준다 */
  async function renderDiaryMemo() {
    const host = $('#wdPage');
    if (!host) return;
    const wk = diaryWeekInfo();
    const key = state.diaryMonth || `${wk.year}-${pad(weekMonthOf(wk.start))}`;
    const ym = memoYearMonth(key);
    let rec = null;
    try { rec = await getMemo(key); } catch (e) { rec = null; }
    if (!rec) rec = { month: key, items: [], note: '' };
    state.diaryMemo = { month: key, rec };        // 사진 배치(이동·크기)에서 쓸 기록
    if (state.photoSel && state.photoSel.kind !== 'diaryMemo') state.photoSel = null;
    if (state.photoSel && state.photoSel.month !== key) state.photoSel = null;
    const items = ((rec && rec.items) || []).slice().sort((a, b) => (a.z || 1) - (b.z || 1));
    revokeAll();
    const blocks = [];
    for (const it of items) {
      const geom = `left:${Number(it.x).toFixed(2)}%;top:${Number(it.y).toFixed(2)}%;` +
        `width:${Number(it.w).toFixed(2)}%;height:${Number(it.h).toFixed(2)}%;z-index:${it.z || 1}`;
      if (it.type === 'photo') {
        const u = await photoUrl(it.photoId, false);
        if (!u) continue;
        // 사진 배치를 켜면 이 상자를 눌러 선택하고 끌어 옮기거나 모서리로 크기를 바꾼다
        blocks.push(`<span class="wms-item wms-photo" data-id="${it.id}" data-pid="${it.photoId}"` +
          ` data-ar="${(Number(it.ar) || 0.75).toFixed(3)}" style="${geom}">` +
          `<img src="${u}" alt="" draggable="false"><i class="wms-handle" aria-hidden="true"></i></span>`);
      } else {
        blocks.push(`<div class="wms-item wms-note" data-id="${it.id}" style="${geom}">${esc(it.text || '')}</div>`);
      }
    }
    const photos = items.filter(i => i.type === 'photo').length;
    const notes = items.length - photos;
    const sub = items.length
      ? `사진 ${photos}장 · 글상자 ${notes}개`
      : '자유 배치 메모';
    const stage = blocks.length
      ? blocks.join('')
      : `<div class="wms-empty"><b>${ym.month}월 메모</b><span>(비어 있음)</span></div>`;
    host.dataset.page = 'memo';
    // v1.2.2 — ○월 메모 장에는 ⚡ 충전 합계를 넣지 않는다 (자유 배치 공간을 가리지 않게)
    host.innerHTML = `
      ${wdMonthTabs(ym.month, true)}
      <div class="wd-head">
        <span class="wd-mnum">${ym.month}</span>
        <span class="wd-name">MEMO</span>
        <span class="wd-year">${ym.year}</span>
        <span class="wd-range">${ym.month}월 결산 · 가로 A4</span>
      </div>
      <div class="wms-wrap"><div class="wms-stage" id="wmsStage">${stage}</div></div>
      <div class="wms-bar">
        <button type="button" class="mini-btn" id="wmsPrev">‹ ${ym.month}월 마지막 주</button>
        <button type="button" class="mini-btn" id="wmsEdit">✎ 이 달 메모 고치기</button>
        <button type="button" class="mini-btn" id="wmsNext">${ym.month === 12 ? '다음 해 1월' : (ym.month + 1) + '월'} ›</button>
      </div>`;
    // 글상자 글자는 종이 장 높이에 맞춰 키운다 (PDF 와 같은 자리, 읽을 수 있는 크기)
    const stageEl = $('#wmsStage');
    if (stageEl) {
      const h = stageEl.getBoundingClientRect().height || 320;
      const fs = Math.max(9, Math.min(24, h * 0.026));
      $$('#wmsStage .wms-note').forEach(el => { el.style.fontSize = fs.toFixed(1) + 'px'; });
    }
    $$('#wdPage .wd-tab').forEach(b => b.addEventListener('click', () => { goDiaryMonth(b.dataset.m); }));
    $('#wmsPrev').addEventListener('click', () => diaryGoPrev());
    $('#wmsNext').addEventListener('click', () => diaryGoNext());
    $('#wmsEdit').addEventListener('click', async () => {
      state.memoMonth = key;
      await setView('memo');
      toast(`${ym.month}월 메모를 고칩니다 · 끌어서 옮기고 모서리로 크기 조절`, 3200);
    });
    applyWeekZoom();
    paintPhotoMode();          // 사진 배치 중이면 선택 표시·아래 바를 되살린다
    updateHeader();
  }

  /** 확대 배율을 화면에 적용한다.
      v1.3.4 — 종이는 언제나 A4 가로 본문(283×195.5mm) 한 장이고, 화면 폭에 맞춰
      종이 전체를 같은 배율로 zoom 한다. 그래서 칸의 가로:세로·글자 크기 대비 칸 폭·
      줄바꿈이 화면에서도 PDF 주간 장과 똑같다.
      세로 화면에서는 종이가 화면보다 넓어(900px 상당) 좌우로 밀어 보고,
      가로 화면에서는 화면 폭을 꽉 채운 뒤 남는 아래는 세로로 스크롤한다. */
  const MM_PX = 96 / 25.4;                        // CSS 1mm = 3.7795px
  const WD_PAPER_PX_W = 283 * MM_PX;              // PDF 주간 장과 같은 본문 폭 (1069.6px)
  const WD_PAPER_PX_H = 195.5 * MM_PX;            // 같은 본문 높이 (738.9px)
  const WD_PAPER_W = 900;                         // 세로 화면에서 종이를 그리는 기준 폭(px)
  /** 종이 메모 칸 한 줄에 들어가는 폭 — 252px(283mm 종이에서 여백·칸 간격을 뺀 본문 폭) ÷
      8.2pt(10.9333px) = 23.05em. 화면 배율(zoom)과 상관없는 고정 비율이라, 일간 메모 칸의
      글자 크기를 이 값으로 나누면 세 곳(일간·주간 화면·PDF)의 줄바꿈 자리가 같아진다. (v1.3.5) */
  const PAPER_MEMO_EM = 23.05;
  const MEMO_FS_MIN = 12.2;                       // 일간 메모가 너무 작아지지 않게
  const MEMO_FS_MAX = 15;                         // 넓은 화면에서도 글자가 커지지 않게
  /** 일간 ‘하루 일과 메모’ 칸의 한 줄 글자 수를 주간·PDF 날짜 칸과 똑같이 맞춘다 (v1.3.5)
      폰 폭(360px)에서 좌우 여백을 뺀 본문 286px ÷ 23.05 = 12.4px — 지금까지의 13.5px 보다
      한 줄에 들어가는 글자 수가 주간 칸과 같아진다. 화면이 넓으면 그만큼 글자도 커진다. */
  function fitMemoInput() {
    const t = $('#memoInput');
    if (!t) return;
    const cs = getComputedStyle(t);
    const pad = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
    const room = t.clientWidth - pad;              // 글자가 앉는 본문 폭 (clientWidth 는 안쪽 여백 포함, 테두리 제외)
    if (!(room > 60)) return;
    const fs = clampNum(room / PAPER_MEMO_EM, MEMO_FS_MIN, MEMO_FS_MAX);
    const cur = parseFloat(t.style.getPropertyValue('--memo-fs'));
    if (Math.abs(cur - fs) < 0.05) return;
    t.style.setProperty('--memo-fs', fs.toFixed(2) + 'px');
  }
  function isWideLayout() {
    return window.innerWidth >= 680 || window.innerWidth > window.innerHeight;
  }
  function applyWeekZoom() {
    if (state.view === 'week' && state.weekMode === 'diary' && state.diaryPage === 'memo') return applyDiaryMemoSize();
    const z = clampNum(state.weekZoom || 1, WEEK_ZOOM_MIN, WEEK_ZOOM_MAX);
    state.weekZoom = z;
    const page = $('#wdPage');
    const scroll = $('#wdScroll');
    const room = Math.max(240, (scroll ? scroll.clientWidth : 392) - 12);
    // v1.5.1 — 기준점은 폰이다 (사용자 제안 2026-12-06).
    //   종이가 종이에 그려지는 ‘배치 폭’은 언제나 폰에서 쓰는 WD_PAPER_PX_W(A4 가로 본문) 하나뿐이고,
    //   화면이 넓으면 칸 폭·글자 크기를 다시 흘리지 않고 종이 전체를 zoom 으로만 키워 보여 준다.
    //   그래서 폰·아이패드(768·1024·1366)·PC 어디서 봐도 줄바꿈·사진 자리·계좌 카드 좌표가 같은 비율로 겹치고,
    //   PDF(같은 종이 폭으로 찍는다)와도 1px 안에서 맞는다. width 는 절대 건드리지 않는다.
    let base = Math.max(WD_PAPER_W, room);
    // 화면과 몇 px 차이(가로 화면 7px 등)는 종이를 줄여 맞춘다 — 그 정도로는 글자가 그대로다
    if (room >= WD_PAPER_W - 12 && room < WD_PAPER_W) base = room;
    // v1.5.2 — 확대는 CSS zoom 이 아니라 transform: scale 로 한다.
    //   iOS·iPadOS Safari(WebKit)에서는 zoom 을 걸면 그림·상자만 커지고 작은 글자는
    //   제 크기로 남아 ‘사진만 확대되고 글자는 작아지는’ 문제가 있었다(사용자 제보).
    //   transform 은 글자·선·사진·계좌 카드를 한 덩어리로 같은 배율로 키우므로
    //   화면에서 본 비율이 PDF 와 똑같고, 두 손가락 확대도 그대로 배율만 바뀐다.
    //   바깥 .wd-stage 를 확대된 크기로 잡아 스크롤 범위를 정확히 만든다.
    const s = (base / WD_PAPER_PX_W) * z;
    if (page) {
      // v1.4.1 — ○월 메모 장(applyDiaryMemoSize)이 종이에 직접 넣어 둔 width 를 지운다.
      //   그 값이 남으면 주간 장이 폰 폭(약 330px)으로 줄어 4열이 다시 찌그러진다(사용자 제보).
      page.style.removeProperty('width');
      page.style.removeProperty('zoom');
      page.style.transform = 'scale(' + s + ')';
    }
    const stage = $('#wdStage');
    if (stage) {
      stage.style.width = (WD_PAPER_PX_W * s).toFixed(2) + 'px';
      stage.style.height = (WD_PAPER_PX_H * s).toFixed(2) + 'px';
    }
    if (page) {
      // 종이가 화면보다 넓으면(밀어서 보는 화면) 좌우 스크롤을 허용한다
      document.body.classList.toggle('wd-paper', base > room + 1);
    }
    const label = $('#wzLabel');
    if (label) {
      // 100% = 종이를 900px 폭 그대로 (옆으로 밀어 보는 기본 배율), 그보다 줄이면 70%·50%
      const fits = base <= WD_PAPER_W + 0.5;
      label.textContent = Math.abs(z - 1) <= 0.001
        ? (fits ? '100%' : '맞춤')
        : Math.round(z * 100) + '%';
    }
    const out = $('#wzOut');
    if (out) out.disabled = z <= WEEK_ZOOM_MIN + 0.001;
    // 종이 배율이 바뀌면(px 반올림) 3칸 카드 글자를 다시 맞춘다 (v1.3.11)
    if (page && state.view === 'week' && state.diaryPage === 'week') scheduleAccFit(page);
    paintWeekHint();
  }
  /** 지금 화면 폭이 넓은가 — 힌트 문구를 고른다 */
  function paintWeekHint() {
    const hint = $('#wdHint');
    if (!hint) return;
    if (state.diaryPage === 'memo') {
      hint.textContent = state.photoMode
        ? '사진을 눌러 선택한 뒤 끌어 옮기고, 모서리를 끌거나 아래 버튼으로 크기를 바꿉니다 · 이 자리 그대로 PDF 결산 장에 찍힙니다'
        : '‹ › 로 달을 넘기고 월 색인을 눌러 그 달로 갑니다 · 사진을 누르면 크게 보기 · 🖼️ 사진 배치로 사진을 옮기거나 ✎ 이 달 메모 고치기로 글상자를 고칩니다';
      return;
    }
    if (state.photoMode) {
      hint.textContent = '사진을 눌러 선택한 뒤 끌어 옮기고, 아래 버튼으로 크기·자르기·삭제를 합니다 · 이 자리 그대로 PDF에 찍힙니다';
      return;
    }
    if (state.penMode) {
      hint.textContent = '종이 위에 바로 그립니다 — 칸에 펜을 대면 그 칸(글·사진 위)에 써지고, [✏️ 펜슬만] 이면 손가락은 종이를 밀어 봅니다';
      return;
    }
    hint.textContent = isWideLayout()
      ? '날짜 칸을 누르면 그날 일간 기록으로 이동합니다 · 사진을 누르면 크게 보기 · 두 손가락으로 확대'
      : '넓은 종이 다이어리입니다 — 옆으로 밀어 보세요 · 날짜 칸을 누르면 그날 일간 · 사진을 누르면 크게 보기 · 두 손가락으로 확대';
  }

  /* ---------------- 날짜 칸 사진 자유 배치 (v1.1.8 · 좌표계 개편 v1.3.2) ----------------
     사진마다 날짜 칸 본문(계좌 줄 위) 대비 자리 layout { x, y, w, h, u } 를 남긴다.
     자리를 아직 정하지 않은 사진은 칸 아래쪽에 나란히(기본 배치) 놓고,
     사진 배치 모드에서 끌거나 크기를 바꾸면 그 자리부터 layout 이 생긴다.

     v1.3.2 — x·y·w·h 를 모두 ‘칸 폭’ 기준 백분율로 바꿨다(u:'w').
     칸의 가로:세로가 달라져도(세로↔가로 회전·확대·PDF 가로 A4 칸) 사진 상자의 모양과
     자리가 같은 비율로 따라가므로, 예전처럼 세로 화면에서 잡은 자리가 가로 화면에서
     늘어나거나 글자 위로 튀지 않는다. 상자 높이는 늘 사진의 원본 비율(w/h)에서 구한다. */
  const PH_MIN_W = 8;               // 칸 폭 대비 가장 작은 사진 폭 (%)
  const PH_PRESETS = { small: 18, normal: 30, large: 46 };
  const PH_MAX_PHOTOS = Infinity;   // v1.5.2 — 칸에 넣은 사진을 모두 보여 준다(+N 으로 숨기지 않는다)

  function photoAr(p) {
    const w = Number(p && p.w) || 0, h = Number(p && p.h) || 0;
    return (w > 0 && h > 0) ? w / h : 0.75;
  }
  /** 저장된 layout 이 쓸 만한지 — 값을 확인해 돌려준다.
      u:'w' 면 x·y·w·h 가 모두 ‘칸 폭’ 기준(v1.3.2), u:'h' 면 예전처럼 x·w 는 폭,
      y·h 는 칸 높이 기준이다. 예전 값은 화면에 처음 앉힐 때 paintFreePhoto 가 폭 기준으로 옮긴다. */
  function photoLayoutOf(p) {
    const L = p && p.layout;
    if (!L || typeof L !== 'object') return null;
    const x = Number(L.x), y = Number(L.y), w = Number(L.w), h = Number(L.h);
    if (![x, y, w].every(v => Number.isFinite(v))) return null;
    if (!(w > 0.5)) return null;
    const w2 = clampNum(w, PH_MIN_W, 100);
    if (L.u === 'w') {
      return { x: clampNum(x, 0, 100), y: clampNum(y, 0, 300), w: w2,
               h: (Number.isFinite(h) && h > 0) ? h : w2, u: 'w' };
    }
    if (!Number.isFinite(h) || !(h > 0.5)) return null;
    return { x: clampNum(x, 0, Math.max(0, 100 - w2)), y: clampNum(y, 0, 100), w: w2,
             h: clampNum(h, 1, 100), u: 'h' };
  }
  /** 날짜 칸 사진 레이어 HTML — prefix 'wd'(앱 화면) / 'yw'(PDF)
      v1.5.2 — 칸 전체(.wd-dbody)가 스케치북이다. 자리를 아직 정하지 않은 사진도
      ‘자동 배치’로 표시해 두고, 칸에 붙은 뒤 autoPlacePhotos 가 서로 겹치지 않게 앉힌다. */
  async function photoLayerHtml(day, prefix, urlFn) {
    const all = day.photos || [];
    const list = all.slice(0, PH_MAX_PHOTOS);
    if (!list.length) return '';
    const items = [];
    let auto = 0;
    for (const p of list) {
      let u = '';
      try { u = await urlFn(p.id); } catch (e) { u = ''; }
      if (!u) continue;
      const ar = photoAr(p).toFixed(3);
      const L = photoLayoutOf(p);
      const common = `data-date="${day.date}" data-pid="${p.id}" data-ar="${ar}"`;
      // 앱 화면(주간 종이)은 화면 밖 사진을 미루어 받고, 원본으로 갈아 끼울 때 쓸 사진 id 를 남긴다
      const extra = prefix === 'wd' ? ` data-pid="${p.id}" loading="lazy" decoding="async"` : '';
      const img = `<img src="${u}" alt="" draggable="false"${extra}>`;
      const handle = `<i class="${prefix}-ph-handle" aria-hidden="true"></i>`;
      if (L) {
        // 자리는 data 속성에 담아 두고, 칸에 붙은 뒤 paintFreePhoto 가 실제 크기로 앉힌다
        const pos = `data-lx="${L.x}" data-ly="${L.y}" data-lw="${L.w}" data-lu="${L.u}"` +
          (L.u === 'h' ? ` data-lh="${L.h}"` : '');
        items.push(`<span class="${prefix}-ph ph-free" ${common} ${pos}>${img}${handle}</span>`);
      } else {
        items.push(`<span class="${prefix}-ph ph-free ph-auto" ${common} data-auto="${auto++}">${img}${handle}</span>`);
      }
    }
    if (!items.length) return '';
    return `<div class="${prefix}-phlayer">${items.join('')}</div>`;
  }
  /** 처음 넣은 사진들의 기본 자리 — 서로 겹치지 않게 칸 아래쪽부터 격자로 채운다.
      ars: 사진 비율(가로/세로) 목록, bottom: 칸 위에서부터 ‘폭 기준 %’로 잰 바닥 한계
      (계좌 카드 바로 위). 좌표는 저장하지 않는다 — 사진 수와 비율만으로 늘 같은 답이 나온다. */
  function autoPhotoGrid(ars, bottom) {
    const n = ars.length;
    if (!n) return [];
    const cols = n <= 1 ? 1 : n === 2 ? 2 : n === 3 ? 3 : n === 4 ? 2 :
                 n <= 9 ? 3 : n <= 16 ? 4 : n <= 25 ? 5 : 6;
    const gapX = 2, gapY = 2, margin = 3;
    const maxW = (100 - margin * 2 - gapX * (cols - 1)) / cols;
    // 한 장·두 장은 칸을 다 덮지 않게 적당한 크기로 — 여러 장은 칸 폭을 나눠 쓴다
    const targetW = n === 1 ? 46 : n === 2 ? 44 : n === 3 ? 30 : n === 4 ? 44 : maxW;
    const rows = [];
    for (let i = 0; i < n; i += cols) rows.push(ars.slice(i, i + cols).map((ar, j) => ({ i: i + j, ar })));
    const heightOf = (row, w) => Math.max.apply(null, row.map(o => w / (o.ar > 0 ? o.ar : 0.75)));
    let w = Math.min(maxW, targetW);
    let total = rows.reduce((sum, row) => sum + heightOf(row, w), 0) + gapY * (rows.length - 1);
    if (total > bottom && total > 0) {
      w = Math.max(PH_MIN_W, w * (bottom / total));
      total = rows.reduce((sum, row) => sum + heightOf(row, w), 0) + gapY * (rows.length - 1);
    }
    const out = new Array(n);
    let yBottom = Math.max(0, bottom);
    for (let ri = rows.length - 1; ri >= 0; ri--) {
      const row = rows[ri];
      const h = heightOf(row, w);
      const y = Math.max(0, yBottom - h);
      const x0 = (100 - (row.length * w + (row.length - 1) * gapX)) / 2;
      row.forEach((o, j) => {
        out[o.i] = { x: x0 + j * (w + gapX), y, w };
      });
      yBottom = y - gapY;
    }
    return out;
  }
  /** 자동 배치 사진을 지금 칸 크기에 맞춰 앉힌다 — 화면·PDF 가 같은 함수를 쓴다 */
  function autoPlacePhotos(layer) {
    const autos = Array.from(layer.querySelectorAll('.wd-ph[data-auto], .yw-ph[data-auto]'));
    if (!autos.length) return;
    const box = layer.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const k = box.width / box.height;                       // 칸 폭 ÷ 칸 높이
    let bottom = 100 / k;                                   // 칸 전체 높이 (폭 기준 %)
    // 계좌 카드는 레이어 밖(본문의 마지막 줄)에 있으므로 본문에서 찾는다
    const body = layer.closest ? layer.closest('.wd-dbody, .yw-dbody') : null;
    const acc = body ? body.querySelector('.accq, .yw-acc-line') : null;
    if (acc) {
      const ab = acc.getBoundingClientRect();
      const limit = (ab.top - box.top) / box.width * 100 - 1;   // 계좌 카드 1% 위까지
      if (limit > 8) bottom = limit;
    }
    const layouts = autoPhotoGrid(autos.map(el => Number(el.dataset.ar) || 0.75), bottom);
    autos.forEach((el, i) => {
      const L = layouts[i];
      if (!L) return;
      el.dataset.lu = 'w';
      el.dataset.lx = L.x.toFixed(2);
      el.dataset.ly = L.y.toFixed(2);
      el.dataset.lw = L.w.toFixed(2);
      paintFreePhoto(el);
    });
  }
  /** 자유 배치 사진 한 장을 지금 칸 크기에 맞춰 앉힌다 (v1.3.2).
      저장값은 모두 ‘칸 폭’ 기준이라 칸의 가로:세로가 달라져도 같은 모양·같은 자리다.
      높이는 저장값이 아니라 사진의 원본 비율(ar)에서 구하므로 절대 찌그러지지 않는다.
      예전(u:'h') 값은 지금 보이는 자리를 그대로 폭 기준으로 옮겨 한 번만 담는다. */
  function paintFreePhoto(el) {
    const layer = el && el.closest ? el.closest('.wd-phlayer, .yw-phlayer') : null;
    if (!layer) return;
    const box = layer.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const ar = Number(el.dataset.ar) || 0.75;
    if (!(ar > 0)) return;
    const k = box.width / box.height;              // 칸 폭 ÷ 칸 높이
    let x = Number(el.dataset.lx), y = Number(el.dataset.ly), w = Number(el.dataset.lw);
    if (![x, y, w].every(v => Number.isFinite(v)) || !(w > 0)) return;
    if (el.dataset.lu !== 'w') {
      // 예전 저장값 — y 는 칸 높이 기준이었다. 저장할 때의 칸 비율은
      // (그때 상자가 사진 비율로 맞았으므로) ar × h ÷ w 로 되살릴 수 있다.
      // 이렇게 옮기면 어느 화면에서 열든 ‘처음 잡은 그 자리’로 돌아간다.
      const hOld = Number(el.dataset.lh) || 0;
      const kRef = (hOld > 0 && w > 0) ? (ar * hOld / w) : k;
      y = y / (kRef > 0 ? kRef : k);
      el.dataset.lx = x.toFixed(3);
      el.dataset.ly = y.toFixed(3);
      el.dataset.lw = w.toFixed(3);
      el.dataset.lu = 'w';
      delete el.dataset.lh;
      if (el.dataset.date && el.dataset.pid) {
        savePhotoLayout(el.dataset.date, el.dataset.pid, { x, y, w, h: w / ar }).catch(() => { /* 다음에 다시 */ });
      }
    }
    let wPct = w;                                  // 가로 (%) — 칸 폭 기준
    let hPct = w / ar * k;                         // 세로 (%) — 사진 비율을 지키는 값
    let topPct = y * k;                            // 위 (%) — 폭 기준 자리를 높이 기준으로
    // 칸보다 커지면 통째로 줄여 넣는다 (비율·자리 관계 그대로)
    if (hPct > 100) { const s = 100 / hPct; wPct *= s; hPct = 100; topPct *= s; }
    if (wPct > 100) { const s = 100 / wPct; wPct = 100; hPct *= s; topPct *= s; }
    const leftPct = Math.min(Math.max(0, x), Math.max(0, 100 - wPct));
    topPct = Math.min(Math.max(0, topPct), Math.max(0, 100 - hPct));
    el.style.left = leftPct.toFixed(2) + '%';
    el.style.top = topPct.toFixed(2) + '%';
    el.style.width = wPct.toFixed(2) + '%';
    el.style.height = hPct.toFixed(2) + '%';
    paintWeekMemoZoom(el, leftPct, topPct, wPct);
  }
  /** 주간 MEMO 칸 사진 우상단의 작은 🔍 — 글 입력칸 위(z-index 3) 레이어에 같은 자리로 놓는다.
      사진 자리·크기가 바뀔 때마다(paintFreePhoto) 같이 따라간다 (v1.5.4). */
  function paintWeekMemoZoom(el, leftPct, topPct, wPct) {
    const body = el && el.closest ? el.closest('.wd-wm-body') : null;
    if (!body) return;
    const layer = body.querySelector('.wd-wm-zooms');
    if (!layer) return;
    const pid = String(el.dataset.pid || '');
    if (!pid) return;
    const b = Array.from(layer.querySelectorAll('.wd-wm-zoom')).find(x => x.dataset.pid === pid);
    if (!b) return;
    b.style.left = (leftPct + wPct).toFixed(2) + '%';
    b.style.top = topPct.toFixed(2) + '%';
    b.style.display = 'block';
  }
  /** 한 칸(레이어)의 사진을 지금 크기에 다시 앉힌다 — 저장된 자리 + 기본(자동) 배치 */
  function repaintPhotoLayer(layer) {
    if (!layer || !layer.querySelectorAll || !layer.isConnected) return;
    layer.querySelectorAll('.ph-free:not(.ph-auto)').forEach(el => paintFreePhoto(el));
    const box = layer.getBoundingClientRect();
    if (!box.width || !box.height) return;
    // 자르기로 사진 자유 배치 상자의 높이를 다시 계산할 때 쓰는 기준 비율 (앱 종이 칸만)
    if (layer.classList.contains('wd-phlayer')) state.wdLayerRatio = box.width / box.height;
    // 자리를 아직 정하지 않은 사진 — 서로 겹치지 않는 기본 격자 (v1.5.2)
    autoPlacePhotos(layer);
  }
  /** 주간 종이의 사진을 선명한 사본으로 갈아 끼운다 (v1.3.12)
      그릴 때는 목록용 썸네일로 빠르게 칸을 채우고, 원본(긴 변 2400 초과면 2000px 사본)이
      준비되는 대로 같은 자리의 그림만 바꾼다 — 칸·사진 크기는 백분율이라 화면이 흔들리지 않는다. */
  async function upgradeWeekPhotoQuality(host) {
    if (!host) return;
    const imgs = Array.from(host.querySelectorAll('img[data-pid]'));
    if (!imgs.length) { host.dataset.pq = 'screen'; return; }
    host.dataset.pq = 'busy';
    // 폰이 한꺼번에 큰 사진을 여러 장 디코드하지 않게 세 장씩 차례로 (v1.3.12)
    const queue = imgs.slice();
    const worker = async () => {
      while (queue.length) {
        const img = queue.shift();
        try {
          const u = await photoUrl(img.dataset.pid, 'screen');
          if (!u || !img.isConnected) continue;
          if (img.getAttribute('src') !== u) img.src = u;
          img.dataset.q = 'screen';
        } catch (e) { /* 그 사진은 썸네일 그대로 둔다 */ }
      }
    };
    await Promise.all([worker(), worker(), worker()]);
    if (host.isConnected) host.dataset.pq = 'screen';
  }

  /* v1.5.3 — 사진 전용 영역(.wd-pharea/.yw-pharea)은 날짜 칸(v1.5.2)에 이어 MEMO 칸에서도
     없앴다. 사진은 이제 칸 본문 전체를 좌표 공간으로 쓰는 레이어(.wd-phlayer)에만 놓이므로,
     영역 높이를 사진에 맞춰 정하던 layoutPhotoAreas 는 더 쓰지 않는다. */

  /** 사진을 칸 안에 다시 앉힌다 — 그리기 직후·회전·확대·글꼴 로딩 뒤에 부른다 */
  function syncPhotoHeights(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('.wd-phlayer, .yw-phlayer').forEach(repaintPhotoLayer);
  }
  /* 칸(레이어) 크기가 바뀌면 그때마다 사진을 다시 앉힌다 — 회전·확대·창 크기·PDF 판이
     바뀌어도 사진 비율과 자리가 흔들리지 않게 하는 안전장치 (v1.3.2) */
  const phLayerResize = (typeof ResizeObserver === 'function')
    ? new ResizeObserver(entries => { for (const e of entries) repaintPhotoLayer(e.target); })
    : null;
  function watchPhotoLayers(root) {
    if (!phLayerResize || !root || !root.querySelectorAll) return;
    root.querySelectorAll('.wd-phlayer, .yw-phlayer').forEach(layer => {
      try { phLayerResize.observe(layer); } catch (e) { /* 무시 */ }
    });
  }
  function unwatchPhotoLayers() {
    if (phLayerResize) { try { phLayerResize.disconnect(); } catch (e) { /* 무시 */ } }
  }

  function photoShortDate(date) {
    if (isWeekMemoDate(date)) return '이번 주 메모';
    const p = String(date || '').split('-');
    return p.length === 3 ? `${Number(p[1])}.${p[2]}` : String(date || '');
  }
  function photoLayerOf(el) {
    const layer = el && el.closest ? el.closest('.wd-phlayer') : null;
    if (!layer) return null;
    const box = layer.getBoundingClientRect();
    if (!box.width || !box.height) return null;
    return { layer, box };
  }
  /** 칸(레이어)의 ‘화면 기준’ 크기.
      v1.5.2 — 종이 확대를 transform: scale 로 바꾸면서 getBoundingClientRect 가
      언제나 화면에 보이는 크기(확대된 크기)를 돌려준다. 그래서 배율을 따로 곱하지 않는다
      (예전 CSS zoom 은 브라우저에 따라 레이아웃 크기를 돌려줘 zoom 배율을 곱해야 했다). */
  function wdVisualBox(el) {
    const r = el.getBoundingClientRect();
    return { w: r.width, h: r.height };
  }
  /** 화면에 놓인 사진의 지금 자리 — 모두 칸 ‘폭’ 기준 백분율 (v1.3.2) */
  function photoLayoutOnScreen(el) {
    const lb = photoLayerOf(el);
    if (!lb) return null;
    const b = el.getBoundingClientRect();
    return {
      x: (b.left - lb.box.left) / lb.box.width * 100,
      y: (b.top - lb.box.top) / lb.box.width * 100,
      w: b.width / lb.box.width * 100,
      h: b.height / lb.box.width * 100
    };
  }
  /** 사진 상자를 폭 기준 자리(L)로 바로 앉힌다 — 자리·크기는 data 속성에 남긴다 */
  function applyPhotoLayout(el, L) {
    if (!el || !L) return;
    const lb = photoLayerOf(el);
    el.classList.add('ph-free');
    delete el.dataset.auto;                  // 손으로 잡은 사진은 자동 배치에서 뺀다
    if (lb && el.parentElement !== lb.layer) lb.layer.appendChild(el);
    el.dataset.lu = 'w';
    el.dataset.lx = Number(L.x).toFixed(2);
    el.dataset.ly = Number(L.y).toFixed(2);
    el.dataset.lw = Number(L.w).toFixed(2);
    delete el.dataset.lh;
    paintFreePhoto(el);
  }
  /** 사진 배치를 그 날 기록에 저장한다 (layout = null 이면 기본 배치로 되돌림)
      저장은 늘 ‘칸 폭’ 기준 + 사진 비율로 맞춘 높이 — 화면을 돌려도 같은 자리다 (v1.3.2) */
  async function savePhotoLayout(date, pid, layout) {
    if (!date || !pid) return;
    if (isWeekMemoDate(date)) return saveWeekMemoLayout(weekMemoDateOf(date), pid, layout);
    const day = await getDay(date);
    const p = (day.photos || []).find(x => x.id === pid);
    if (!p) return;
    if (layout) {
      const ar = photoAr(p);
      const w = Number(layout.w) || 0;
      const h = Number(layout.h) > 0 ? Number(layout.h) : w / ar;
      p.layout = {
        x: Number(Number(layout.x).toFixed(2)), y: Number(Number(layout.y).toFixed(2)),
        w: Number(w.toFixed(2)), h: Number(h.toFixed(2)), u: 'w'
      };
    } else {
      delete p.layout;
    }
    await putDay(day);
    if (state.weekDays) state.weekDays[date] = day;
  }

  /* ---------------- 주간 종이 MEMO 칸 (v1.4.0) ----------------
     주간 장 왼쪽 위 MEMO 칸은 그 주 일요일 기록의 day.weekMemo 에 담는다.
       day.weekMemo = { note: '이번 주 글 메모', photos: [{ id, w, h, ts, layout }] }
     · 칸을 누르면 그 자리에서 바로 글을 쓰고(자동 저장) ＋ 사진으로 사진을 붙인다
     · 🖼️ 사진 배치에서 사진을 눌러 끌거나 크기를 바꾼다 (날짜 칸 사진과 같은 ‘칸 폭 기준’ 좌표)
     · 폰↔PC 동기화는 날 기록 그대로 실려 가고, PDF(현재 화면·한 달·1년)에도 같은 자리로 찍힌다 */
  const WM_PREFIX = 'week:';
  function weekMemoKeyOf(date) { return WM_PREFIX + String(date || ''); }
  function isWeekMemoDate(date) { return String(date || '').indexOf(WM_PREFIX) === 0; }
  function weekMemoDateOf(date) { return String(date || '').slice(WM_PREFIX.length); }
  /** 주 기록 안의 주간 메모를 꺼내고 모양을 맞춘다 (없으면 만들지 않고 빈 값을 돌려준다) */
  function normalizeWeekMemo(wm) {
    if (!wm || typeof wm !== 'object') return { note: '', photos: [] };
    if (typeof wm.note !== 'string') wm.note = '';
    if (!Array.isArray(wm.photos)) wm.photos = [];
    wm.photos = wm.photos.filter(p => p && p.id);
    // ✍️ MEMO 칸 손글씨 (v1.5.7)
    if (wm.draw) wm.draw = normalizeDraw(wm.draw) || null;
    return wm;
  }
  function weekMemoOf(day) {
    if (!day) return { note: '', photos: [] };
    if (!day.weekMemo || typeof day.weekMemo !== 'object') day.weekMemo = { note: '', photos: [] };
    return normalizeWeekMemo(day.weekMemo);
  }
  /** 지금 화면에 그려진 주간 장의 일요일 기록 (state.weekDays 에서) */
  function weekMemoDayOf(dateKey) {
    const key = weekMemoDateOf(dateKey);
    return (state.weekDays && state.weekDays[key]) || null;
  }
  /** 주간 메모의 사진 목록 (그 주 일요일 기록 기준) */
  function weekMemoPhotos(date) {
    const day = weekMemoDayOf(date);
    return day ? weekMemoOf(day).photos : [];
  }
  /** 칸 안 글 메모 — 타이핑을 멈추면 그 주 일요일 기록에 담는다
      v1.4.2 — 앱을 바로 닫아도 방금 쓴 글이 사라지지 않게:
        · 입력할 때마다 localStorage 에 임시 사본을 둔다 (동기 저장 — 앱이 곧바로 꺼져도 남는다)
        · pagehide·beforeunload·화면 가림(hidden) 에서 아직 저장 안 된 글을 기록에 밀어 넣는다
        · 앱을 다시 열면 임시 사본이 기록보다 새것일 때만 되살린다 (다른 기기에서 고친 기록을 덮지 않는다) */
  const WM_DRAFT_KEY = 'nurungji-diary-weekmemo-draft';
  let wmSaveTimer = 0;
  let wmSaveSeq = 0;                 // 저장 순서 — 늦게 시작한 저장이 먼저 끝나 예전 글로 덮어쓰지 않게
  let wmPending = null;              // { dateKey, text, seq } — 아직 기록에 못 넣은 글
  function wmDraftWrite(dateKey, text) {
    const d = { dateKey: String(dateKey || ''), text: String(text == null ? '' : text), ts: Date.now() };
    try { localStorage.setItem(WM_DRAFT_KEY, JSON.stringify(d)); } catch (e) { /* 저장소가 꽉 차면 기록 저장에 맡긴다 */ }
    return d;
  }
  function wmDraftRead() {
    try { return readJSON(localStorage.getItem(WM_DRAFT_KEY)); } catch (e) { return null; }
  }
  /** 임시 사본 지우기 — 같은 글일 때만 지운다 (그 사이 더 새로 쓴 글이 있으면 남긴다) */
  function wmDraftClear(dateKey, text) {
    const same = d => d && d.dateKey === String(dateKey || '')
      && (text == null || String(d.text == null ? '' : d.text) === String(text == null ? '' : text));
    try {
      const d = wmDraftRead();
      if (same(d)) localStorage.removeItem(WM_DRAFT_KEY);
    } catch (e) { /* 무시 */ }
  }
  async function saveWeekMemoNow(dateKey, text, seq) {
    const day = await getDay(dateKey);
    if (seq != null && seq !== wmSaveSeq) return;      // 더 새 입력이 있으면 그 입력이 저장한다
    weekMemoOf(day).note = String(text == null ? '' : text);
    await putDay(day);
    if (state.weekDays) state.weekDays[dateKey] = day;
    wmDraftClear(dateKey, text);
  }
  function scheduleWeekMemoSave(dateKey, text) {
    const value = String(text == null ? '' : text);
    const seq = ++wmSaveSeq;
    wmPending = { dateKey, text: value, seq };
    wmDraftWrite(dateKey, value);
    clearTimeout(wmSaveTimer);
    wmSaveTimer = setTimeout(() => {
      wmSaveTimer = 0;
      const p = wmPending;
      if (!p || p.seq !== seq) return;
      wmPending = null;
      saveWeekMemoNow(p.dateKey, p.text, seq).catch(() => { /* 다음 입력에서 다시 저장된다 */ });
    }, 350);
  }
  async function flushWeekMemoSave(dateKey, text) {
    clearTimeout(wmSaveTimer);
    wmSaveTimer = 0;
    const seq = ++wmSaveSeq;
    wmPending = null;
    await saveWeekMemoNow(dateKey, text, seq);
  }
  /** 화면이 가려지거나 앱이 닫히기 직전 — 아직 못 넣은 글을 기록에 넣는다 */
  function flushPendingWeekMemo() {
    const p = wmPending;
    if (!p) return;
    clearTimeout(wmSaveTimer);
    wmSaveTimer = 0;
    wmPending = null;
    saveWeekMemoNow(p.dateKey, p.text, p.seq).catch(() => { /* 임시 사본은 남아 있다 */ });
  }
  window.addEventListener('pagehide', flushPendingWeekMemo);
  window.addEventListener('beforeunload', flushPendingWeekMemo);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') flushPendingWeekMemo();
  });
  /** 다시 열었을 때 — 임시 사본이 그 날 기록보다 새것이면 되살린다 */
  async function recoverWeekMemoDraft(days, dates) {
    const d = wmDraftRead();
    if (!d || !d.dateKey || typeof d.text !== 'string') return;
    if (!dates || dates.indexOf(d.dateKey) < 0) return;
    const day = days && days[d.dateKey];
    if (!day) return;
    const cur = normalizeWeekMemo(day.weekMemo || { note: '', photos: [] }).note;
    if (cur === d.text) { wmDraftClear(d.dateKey, d.text); return; }
    // 다른 기기에서 그 날을 더 최근에 고쳤으면 임시 사본을 버린다
    if ((Number(day.updatedAt) || 0) > (Number(d.ts) || 0)) { wmDraftClear(d.dateKey, d.text); return; }
    weekMemoOf(day).note = d.text;
    await putDay(day);
    wmDraftClear(d.dateKey, d.text);
  }
  /** 메모 칸에 사진 붙이기 — 원본 화질 그대로 담고 그 주 일요일 기록에 단다 */
  async function addWeekMemoPhotos(dateKey, files) {
    const list = Array.from(files || []).filter(Boolean);
    if (!dateKey || !list.length) return 0;
    const day = await getDay(dateKey);
    const wm = weekMemoOf(day);
    let n = 0;
    for (const f of list) {
      try {
        const meta = await importPhotoFile(f, dateKey, 'week');
        wm.photos.push(meta);
        n++;
      } catch (e) { /* 읽지 못한 파일은 건너뛴다 */ }
    }
    await putDay(day);
    if (state.weekDays) state.weekDays[dateKey] = day;
    return n;
  }
  async function deleteWeekMemoPhoto(dateKey, pid) {
    const day = await getDay(dateKey);
    const wm = weekMemoOf(day);
    const idx = wm.photos.findIndex(p => p.id === pid);
    if (idx < 0) return;
    const meta = wm.photos[idx];
    wm.photos.splice(idx, 1);
    if (!wm.note && !wm.photos.length) delete day.weekMemo;
    await putDay(day);
    if (state.weekDays) state.weekDays[dateKey] = day;
    closeLightbox();
    await removePhotoNow(pid, async () => {
      const d2 = await getDay(dateKey);
      const w2 = weekMemoOf(d2);
      w2.photos.splice(Math.min(idx, w2.photos.length), 0, meta);
      await putDay(d2);
      if (state.weekDays) state.weekDays[dateKey] = d2;
      await renderWeekDiary();
    }, () => renderWeekDiary());
  }
  /** 주간 메모 사진의 자리·크기를 그 주 일요일 기록에 저장한다 (날짜 칸 사진과 같은 규칙) */
  async function saveWeekMemoLayout(dateKey, pid, layout) {
    const day = await getDay(dateKey);
    const wm = weekMemoOf(day);
    const p = wm.photos.find(x => x.id === pid);
    if (!p) return;
    if (layout) {
      const ar = photoAr(p);
      const w = Number(layout.w) || 0;
      const h = Number(layout.h) > 0 ? Number(layout.h) : w / ar;
      p.layout = {
        x: Number(Number(layout.x).toFixed(2)), y: Number(Number(layout.y).toFixed(2)),
        w: Number(w.toFixed(2)), h: Number(h.toFixed(2)), u: 'w'
      };
    } else {
      delete p.layout;
    }
    await putDay(day);
    if (state.weekDays) state.weekDays[dateKey] = day;
  }

  /* ---------------- 다이어리 보기의 ○월 메모 장 — 사진 배치 (v1.2.1) ----------------
     주간 ‘다이어리 보기’에서 ○월 메모 장을 보며 상단 🖼️ 사진 배치를 켜면, 그 장의
     사진을 눌러 선택하고 끌어 옮기거나 오른쪽 아래 모서리로 크기를 바꿀 수 있다.
     미선택 사진은 먼저 선택만 되고 움직이지 않는다. 저장은 월별 메모 기록(memos 저장소)
     그대로라서 1년·한 달 PDF 결산 장에도 꼭 같은 자리로 찍힌다. */
  function diaryMemoRec() {
    const dm = state.diaryMemo;
    return dm && dm.rec ? dm.rec : null;
  }
  function diaryMemoItem(itemId) {
    const rec = diaryMemoRec();
    if (!rec || !itemId) return null;
    return (rec.items || []).find(i => i.id === itemId) || null;
  }
  let diaryMemoSaveTimer = 0;
  function scheduleDiaryMemoSave(delay) {
    const rec = diaryMemoRec();
    if (!rec) return;
    clearTimeout(diaryMemoSaveTimer);
    diaryMemoSaveTimer = setTimeout(() => {
      diaryMemoSaveTimer = 0;
      putMemo(rec).catch(() => { /* 다음 입력에서 다시 저장된다 */ });
    }, delay == null ? 300 : delay);
  }
  function selectDiaryMemoPhoto(itemId, pid) {
    const rec = diaryMemoRec();
    state.photoSel = (rec && itemId)
      ? { kind: 'diaryMemo', month: rec.month, itemId: String(itemId), pid: String(pid || '') }
      : null;
    markPhotoSelection();
    paintPhotoBar();
  }
  /** 메모 장 사진 상자의 자리·크기를 2자리로 다듬고 화면에 바로 앉힌다 */
  function applyDiaryMemoGeom(el, item) {
    item.x = Number(clampNum(item.x, 0, 100).toFixed(2));
    item.y = Number(clampNum(item.y, 0, 100).toFixed(2));
    item.w = Number(clampNum(item.w, MEMO_MIN_W, 100).toFixed(2));
    item.h = Number(clampNum(item.h, MEMO_MIN_H, 100).toFixed(2));
    applyMemoGeom(el, item);
  }
  /** 메모 장 사진 포인터 — 미선택이면 선택만, 선택된 사진이면 이동·크기 조절 */
  function diaryMemoPointerDown(ev, el) {
    if (ev.button !== undefined && ev.button !== 0) return;
    const rec = diaryMemoRec();
    const item = diaryMemoItem(el.dataset.id);
    if (!rec || !item || !$('#wmsStage')) return;
    const onHandle = !!(ev.target.closest && ev.target.closest('.wms-handle'));
    ev.preventDefault();
    ev.stopPropagation();
    selectDiaryMemoPhoto(item.id, item.photoId);   // v1.7.5 — 선택과 끌기를 한 번의 터치로 (첫 끌기가 안 먹던 문제)
    diaryMemoDragStart(ev, el, item, onHandle ? 'resize' : 'move');
  }
  function diaryMemoDragStart(ev, el, item, mode) {
    const stage = $('#wmsStage');
    if (!stage) return;
    const vis = wdVisualBox(stage);            // 확대 배율이 걸려 있어도 손가락 이동량 그대로
    if (!vis.w || !vis.h) return;
    const ar = Number(item.ar) || 0.75;
    const sx = ev.clientX, sy = ev.clientY;
    const st = { x: item.x, y: item.y, w: item.w, h: item.h };
    let moved = false, raf = 0;
    const paint = () => { raf = 0; applyMemoGeom(el, item); };
    const onMove = e => {
      const dxPx = e.clientX - sx, dyPx = e.clientY - sy;
      if (!moved && Math.hypot(dxPx, dyPx) < 3) return;
      moved = true;
      const dx = dxPx / vis.w * 100, dy = dyPx / vis.h * 100;
      if (mode === 'resize') {
        const w = clampNum(st.w + dx, MEMO_MIN_W, Math.max(MEMO_MIN_W, 100 - st.x));
        item.w = w;
        item.h = clampNum(w * MEMO_RATIO / ar, MEMO_MIN_H, Math.max(MEMO_MIN_H, 100 - st.y));
      } else {
        item.x = clampNum(st.x + dx, 0, Math.max(0, 100 - item.w));
        item.y = clampNum(st.y + dy, 0, Math.max(0, 100 - item.h));
      }
      clampMemoItem(item);
      if (!raf) raf = requestAnimationFrame(paint);
    };
    const finish = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', finish);
      window.removeEventListener('pointercancel', finish);
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      if (!moved) return;
      applyDiaryMemoGeom(el, item);
      scheduleDiaryMemoSave(0);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', finish);
  }
  /** 아래 바의 작게/보통/크게/−/＋ 를 메모 장 사진에 적용 (캔버스 폭 대비 %) */
  function scaleDiaryMemoPhoto(cur, kind) {
    const item = cur.item;
    const ar = Number(item.ar) || 0.75;
    let w;
    if (kind === 'plus') w = item.w * 1.18;
    else if (kind === 'minus') w = item.w * 0.85;
    else if (kind === 'large') w = Math.max(PH_PRESETS.large, item.w * 1.2);
    else if (kind === 'small') w = Math.min(PH_PRESETS.small, item.w * 0.8);
    else w = PH_PRESETS[kind] || item.w;
    w = clampNum(w, MEMO_MIN_W, 100);
    let h = w * MEMO_RATIO / ar;
    if (h > 100) { h = 100; w = clampNum(h * ar / MEMO_RATIO, MEMO_MIN_W, 100); }
    const cx = item.x + item.w / 2, cy = item.y + item.h / 2;
    item.w = w; item.h = h;
    item.x = clampNum(cx - w / 2, 0, Math.max(0, 100 - w));
    item.y = clampNum(cy - h / 2, 0, Math.max(0, 100 - h));
    clampMemoItem(item);
    applyDiaryMemoGeom(cur.el, item);
    scheduleDiaryMemoSave(0);
  }
  /** ‘초기화’ — 사진을 올릴 때의 기본 크기로 되돌려 장 가운데에 놓는다 */
  function resetDiaryMemoPhoto(cur) {
    const item = cur.item;
    const ar = Number(item.ar) || 0.75;
    let h = 46, w = h * ar / MEMO_RATIO;
    if (w > 68) { w = 68; h = w * MEMO_RATIO / ar; }
    item.w = clampNum(w, MEMO_MIN_W, 100);
    item.h = clampNum(h, MEMO_MIN_H, 100);
    item.x = clampNum((100 - item.w) / 2, 0, Math.max(0, 100 - item.w));
    item.y = clampNum((100 - item.h) / 2, 0, Math.max(0, 100 - item.h));
    clampMemoItem(item);
    applyDiaryMemoGeom(cur.el, item);
    scheduleDiaryMemoSave(0);
  }
  /** ‘앞으로’ — 메모 장 사진을 맨 위로 (월별 메모 기록의 z) */
  function bringSelectedPhotoFront() {
    const cur = selectedPhoto();
    if (!cur) { toast('먼저 사진을 눌러 선택하세요', 2400); return; }
    if (cur.kind !== 'diaryMemo') { toast('‘앞으로’는 ○월 메모 장 사진에만 씁니다', 2600); return; }
    const rec = diaryMemoRec();
    if (!rec) return;
    cur.item.z = memoNextZ(rec);
    cur.el.style.zIndex = String(cur.item.z);
    scheduleDiaryMemoSave(0);
    toast('맨 앞으로 가져왔습니다', 1600);
  }

  function selectedPhoto() {
    const sel = state.photoSel;
    if (!sel) return null;
    if (sel.kind === 'diaryMemo') {
      const rec = diaryMemoRec();
      const item = diaryMemoItem(sel.itemId);
      const el = $(`#wdPage .wms-item[data-id="${sel.itemId}"]`);
      if (!rec || !item || !el) return null;
      return { kind: 'diaryMemo', el, item, month: rec.month, pid: item.photoId, date: '', day: null, photo: null };
    }
    const el = $(`#wdPage .wd-ph[data-date="${sel.date}"][data-pid="${sel.pid}"]`);
    if (!el) return null;
    if (isWeekMemoDate(sel.date)) {
      // 주간 MEMO 칸 사진 (v1.4.0)
      const wmDay = weekMemoDayOf(sel.date);
      const wm = wmDay ? weekMemoOf(wmDay) : { note: '', photos: [] };
      const wphoto = (wm.photos || []).find(x => x.id === sel.pid);
      return { kind: 'weekMemo', el, day: wmDay, photo: wphoto, date: sel.date, pid: sel.pid };
    }
    const day = state.weekDays ? state.weekDays[sel.date] : null;
    const photo = day ? (day.photos || []).find(x => x.id === sel.pid) : null;
    return { kind: 'day', el, day, photo, date: sel.date, pid: sel.pid };
  }
  function markPhotoSelection() {
    const sel = state.photoSel;
    const memo = !!(sel && sel.kind === 'diaryMemo');
    $$('#wdPage .wd-ph').forEach(el => el.classList.toggle('sel',
      !!sel && !memo && el.dataset.date === sel.date && el.dataset.pid === sel.pid));
    $$('#wdPage .wms-item').forEach(el => el.classList.toggle('sel', memo && el.dataset.id === sel.itemId));
  }
  function selectPhoto(date, pid) {
    state.photoSel = (date && pid) ? { kind: 'day', date: String(date), pid: String(pid) } : null;
    markPhotoSelection();
    paintPhotoBar();
  }
  function paintPhotoBar() {
    const cur = selectedPhoto();
    const bar = $('#wdPhotoBar');
    if (bar) bar.classList.toggle('hidden', !state.photoMode);
    ['#wpbSmall', '#wpbNormal', '#wpbLarge', '#wpbMinus', '#wpbPlus', '#wpbCrop', '#wpbReset', '#wpbDelete'].forEach(id => {
      const b = $(id);
      if (b) b.disabled = !cur;
    });
    // ‘앞으로’는 ○월 메모 장 사진에만 쓴다 (날짜 칸 사진은 칸 순서대로 찍힌다)
    const front = $('#wpbFront');
    if (front) {
      const memo = !!(cur && cur.kind === 'diaryMemo');
      front.hidden = !memo;
      front.disabled = !memo;
    }
    const label = $('#wpbLabel');
    if (label) {
      if (cur && cur.kind === 'diaryMemo') {
        const rec = diaryMemoRec();
        const n = rec ? (rec.items || []).filter(i => i.type === 'photo').length : 0;
        label.textContent = `${memoYearMonth(cur.month).month}월 메모 사진` + (n > 1 ? ` (${n}장 중)` : '');
      } else if (cur && cur.kind === 'weekMemo') {
        const n = weekMemoPhotos(cur.date).length;
        label.textContent = '이번 주 메모 사진' + (n > 1 ? ` (${n}장 중)` : '');
      } else {
        const n = state.photoSel && state.photoSel.kind === 'day' && state.weekDays && state.weekDays[state.photoSel.date]
          ? (state.weekDays[state.photoSel.date].photos || []).length : 0;
        label.textContent = cur ? `${photoShortDate(cur.date)} 사진` : '사진을 눌러 선택';
        if (cur && n > 1) label.textContent += ` (${n}장 중)`;
      }
    }
  }
  /** 사진 배치 모드 켜고 끄기 */
  function setPhotoMode(on) {
    const next = !!on;
    state.photoMode = next;
    if (next && state.penMode) { state.penMode = false; paintPenMode(); }   // 두 모드는 함께 켜지 않는다
    if (!next) state.photoSel = null;
    paintPhotoMode();            // 클래스·단추·플로팅 바를 한 곳에서 맞춘다
    // 배치를 켜고 끌 때 사진을 지금 칸 크기에 다시 앉힌다
    const host = $('#wdPage');
    if (host && state.weekMode === 'diary' && state.diaryPage === 'week') syncPhotoHeights(host);
    if (next) toast('사진을 눌러 선택한 뒤 끌어 옮기고, 모서리를 끌거나 아래 버튼으로 크기를 바꾸세요', 3800);
  }
  /** 다시 그린 뒤 모드 표시만 되살린다 */
  function paintPhotoMode() {    const host = $('#weekDiary');
    if (host) host.classList.toggle('photo-mode', !!state.photoMode);
    const btn = $('#wzPhoto');
    if (btn) {
      btn.setAttribute('aria-pressed', state.photoMode ? 'true' : 'false');
      btn.classList.toggle('solid', !!state.photoMode);
      btn.textContent = state.photoMode ? '🖼️ 배치 중' : '🖼️ 사진 배치';
    }
    markPhotoSelection();
    paintPhotoBar();
    paintWeekHint();
  }

  /* ---------------- ✍️ 필기 모드 (v1.5.8) — 주간 종이 위에 바로 긋기
     v1.5.7 은 칸을 누르면 전체 화면 손글씨 판이 열렸다. 사용자는 "난 그냥 글자도 적고 그림도
     배치할 수 있어서 거기에다 줄도 치고 필기로 위에다 덮어서 쓰려고 했는데" 라 했고,
     그 판은 종이와 따로 노는 느낌이었다. v1.5.8 은 판을 열지 않고 종이 위에 그대로 긋는다.
     · 칸마다 이미 있는 투명 canvas(.draw-layer) 가 필기 모드에서 포인터를 직접 받는다
     · 획은 펜을 댄 칸에만 쌓인다(칸 자동 매핑) — 좌표는 그 칸 본문 0~1, 굵기는 폭 %
       라서 v1.5.7 판이 저장한 day.draw / weekMemo.draw 와 100% 같은 모양으로 이어진다
     · 사진 배치와는 함께 켜지지 않는다(한 번에 하나만). */
  function setPenMode(on) {
    const next = !!on;
    state.penMode = next;
    if (next && state.photoMode) setPhotoMode(false);
    if (next) prepareInkPage();          // 빈 칸에도 canvas 를 깔고 포인터를 연결한다
    paintPenMode();
    if (next) toast('종이 위에 바로 씁니다 — 칸에 펜을 대면 그 칸에 쓰이고, 손가락은 [✏️ 펜슬만] 일 때 스크롤합니다', 4200);
  }
  function paintPenMode() {
    const host = $('#weekDiary');
    if (host) {
      host.classList.toggle('pen-mode', !!state.penMode);
      host.classList.toggle('pen-pencil', !!(state.penMode && penInk.pencilOnly));
    }
    const btn = $('#wzPen');
    if (btn) {
      btn.setAttribute('aria-pressed', state.penMode ? 'true' : 'false');
      btn.classList.toggle('solid', !!state.penMode);
      btn.textContent = state.penMode ? '✍️ 필기 중' : '✍️ 필기 모드';
    }
    const bar = $('#wdPenBar');
    if (bar) bar.classList.toggle('hidden', !state.penMode);
    paintPenBar();
    paintWeekHint();
    // 필기 중에는 도구 막대가 아래 안내줄 자리를 쓰므로 안내줄은 숨긴다
    const hintEl = $('#wdHint');
    if (hintEl) hintEl.classList.toggle('hidden', !!state.penMode);
    if (state.penMode) prepareInkPage();
  }

  /** 사진을 끌어 옮기기 / 모서리를 끌어 크기 바꾸기 (Pointer Events — 터치·마우스 공통)
      v1.2.1: 선택되지 않은 사진은 먼저 선택만 되고 움직이지 않는다. 손가락을 살짝 끌어도
      미선택 상태에서는 자리가 그대로이고, 선택된 사진을 다시 끌면 그때 이동·크기 조절된다. */
  function photoDragStart(ev, el, mode) {
    if (ev.button !== undefined && ev.button !== 0) return;
    // v1.7.5 — 미선택 사진도 누른 채 바로 끌 수 있게 (선택만 되고 안 움직이던 첫 터치 제거)
    delete el.dataset.auto;              // 손으로 잡으면 자동 배치에서 빠진다 (v1.5.2)
    const lb = photoLayerOf(el);
    if (!lb) return;
    const st = photoLayoutOnScreen(el);
    if (!st) return;
    const ar = Number(el.dataset.ar) || 0.75;
    // 자유 배치가 되면 상자 높이는 사진 비율로 잡는다 → 다시 그려도 같은 자리에 머문다
    st.h = st.w / ar;
    const layerH = lb.box.height / lb.box.width * 100;      // 칸 높이를 ‘폭’ 기준으로
    if (st.y + st.h > layerH) st.y = Math.max(0, layerH - st.h);
    ev.preventDefault();
    ev.stopPropagation();
    selectPhoto(el.dataset.date, el.dataset.pid);
    if (!el.classList.contains('ph-free')) applyPhotoLayout(el, st);   // 스트립에서 한 장만 떼어 낸다
    const sx = ev.clientX, sy = ev.clientY;
    // 끌기 시작한 순간의 자리를 고정해 둔다 — 이동량은 늘 ‘시작점 기준’으로 더한다 (v1.1.9)
    const x0 = st.x, y0 = st.y, w0 = st.w;
    let moved = false, raf = 0;
    const paint = () => {
      raf = 0;
      el.dataset.lu = 'w';
      el.dataset.lx = st.x.toFixed(2);
      el.dataset.ly = st.y.toFixed(2);
      el.dataset.lw = st.w.toFixed(2);
      paintFreePhoto(el);
    };
    const onMove = e => {
      const dxPx = e.clientX - sx, dyPx = e.clientY - sy;
      if (!moved && Math.hypot(dxPx, dyPx) < 3) return;
      moved = true;
      // 확대 배율이 걸려 있어도 손가락이 움직인 화면 거리 그대로 사진이 따라오게 한다
      const vis = wdVisualBox(lb.layer);
      if (!vis.w || !vis.h) return;
      // 세로 이동도 ‘칸 폭’ 기준으로 센다 — 세로 화면에서 잡은 자리가 가로에서도 같게 보이도록
      const dx = dxPx / vis.w * 100, dy = dyPx / vis.w * 100;
      if (mode === 'resize') {
        const w = clampNum(w0 + dx, PH_MIN_W, Math.max(PH_MIN_W, 100 - x0));
        st.w = w;
        st.h = w / ar;
        st.y = clampNum(y0, 0, Math.max(0, layerH - st.h));
      } else {
        st.x = clampNum(x0 + dx, 0, Math.max(0, 100 - w0));
        st.y = clampNum(y0 + dy, 0, Math.max(0, layerH - st.h));
      }
      if (!raf) raf = requestAnimationFrame(paint);
    };
    const finish = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', finish);
      window.removeEventListener('pointercancel', finish);
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      paint();
      if (moved) savePhotoLayout(el.dataset.date, el.dataset.pid, st).catch(() => { /* 다음 입력에서 다시 저장 */ });
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', finish);
  }

  /** 고른 사진의 크기를 버튼으로 바꾼다 — small/normal/large 또는 plus/minus */
  async function scaleSelectedPhoto(kind) {
    const cur = selectedPhoto();
    if (!cur) return;
    if (cur.kind === 'diaryMemo') { scaleDiaryMemoPhoto(cur, kind); return; }
    const lb = photoLayerOf(cur.el);
    const st = photoLayoutOnScreen(cur.el);
    if (!lb || !st) return;
    const ar = photoAr(cur.photo);
    let w;
    if (kind === 'plus') w = st.w * 1.18;
    else if (kind === 'minus') w = st.w * 0.85;
    else if (kind === 'large') w = Math.max(PH_PRESETS.large, st.w * 1.2);
    else if (kind === 'small') w = Math.min(PH_PRESETS.small, st.w * 0.8);
    else w = PH_PRESETS[kind] || st.w;
    w = clampNum(w, PH_MIN_W, 100);
    const layerH = lb.box.height / lb.box.width * 100;     // 칸 높이 (폭 기준 %)
    let h = w / ar;
    if (h > layerH) { h = layerH; w = clampNum(h * ar, PH_MIN_W, 100); }
    const cx = st.x + st.w / 2, cy = st.y + st.h / 2;
    const L = {
      x: clampNum(cx - w / 2, 0, Math.max(0, 100 - w)),
      y: clampNum(cy - h / 2, 0, Math.max(0, layerH - h)),
      w, h
    };
    applyPhotoLayout(cur.el, L);
    await savePhotoLayout(cur.date, cur.pid, L).catch(() => {});
    paintPhotoBar();
  }

  /** 사진 하나를 기본 자리(칸 아래 나란히)로 되돌린다 */
  async function resetSelectedPhoto() {
    const cur = selectedPhoto();
    if (!cur) return;
    if (cur.kind === 'diaryMemo') {
      resetDiaryMemoPhoto(cur);
      toast('사진을 기본 크기·장 가운데로 되돌렸습니다', 2200);
      return;
    }
    await savePhotoLayout(cur.date, cur.pid, null).catch(() => {});
    await renderWeekDiary();
    selectPhoto(cur.date, cur.pid);
    toast('사진을 기본 자리로 되돌렸습니다', 2200);
  }
  /** 배치 바 [🗑 삭제] — 고른 사진을 바로 지운다 (v1.7.7)
      예전에는 크게 보기(🔍) 안 휴지통으로만 지울 수 있어, 주간 메모에 붙인
      사진을 지울 방법이 안 보였다(사용자 제보). 되돌리기는 그대로 있다. */
  async function deleteSelectedPhoto() {
    const cur = selectedPhoto();
    if (!cur) { toast('먼저 사진을 눌러 선택하세요', 2400); return; }
    if (cur.kind === 'diaryMemo') { await deleteDiaryMemoPhoto(cur.item); return; }
    state.photoSel = null;
    if (cur.kind === 'weekMemo') {
      await deleteWeekMemoPhoto(weekMemoDateOf(cur.date), cur.pid);
      return;
    }
    await deleteWeekDayPhoto(cur.date, cur.pid);
  }
  /** 주간 날짜 칸 사진을 그 날짜 기록에서 지운다 (일간 화면을 거치지 않는다) */
  async function deleteWeekDayPhoto(dateKey, pid) {
    const day = await getDay(dateKey);
    const list = day.photos || [];
    const idx = list.findIndex(p => p.id === pid);
    if (idx < 0) return;
    const meta = list[idx];
    day.photos = list.filter(p => p.id !== pid);
    await putDay(day);
    if (state.weekDays) state.weekDays[dateKey] = day;
    if (state.dayData && state.dayData.date === dateKey) state.dayData = day;
    closeLightbox();
    await removePhotoNow(pid, async () => {
      const d2 = await getDay(dateKey);
      d2.photos = d2.photos || [];
      d2.photos.splice(Math.min(idx, d2.photos.length), 0, meta);
      await putDay(d2);
      if (state.weekDays) state.weekDays[dateKey] = d2;
      await renderWeekDiary();
    }, () => renderWeekDiary());
  }
  /** ○월 메모 장은 종이 한 장이 화면에 통째로 들어오게 폭을 맞춘다 —
      v1.5.2 부터 주간 장과 같은 transform: scale 로 확대한다(zoom 은 Safari 에서
      그림만 커지고 글자는 그대로였다). 바깥 .wd-stage 가 확대된 자리를 차지한다. */
  function applyDiaryMemoSize() {
    const z = clampNum(state.weekZoom || 1, 1, 3);
    const page = $('#wdPage');
    const scroll = $('#wdScroll');
    const stage = $('#wdStage');
    const room = Math.max(240, (scroll ? scroll.clientWidth : 392) - 12);
    if (page) {
      page.style.width = room + 'px';
      page.style.removeProperty('zoom');
      page.style.transform = 'scale(' + z + ')';
    }
    if (stage) {
      stage.style.width = (room * z).toFixed(2) + 'px';
      stage.style.height = (WD_PAPER_PX_H * z).toFixed(2) + 'px';
    }
    document.body.classList.remove('wd-paper');
    const label = $('#wzLabel');
    if (label) label.textContent = z <= 1.001 ? '맞춤' : Math.round(z * 100) + '%';
    const out = $('#wzOut');
    if (out) out.disabled = z <= 1.001;
    paintWeekHint();
  }

  /** 주간 종이 배율을 바꾸되, 초점(화면 좌표) 아래의 종이 지점이 그 자리에 머물게 스크롤을 보정한다.
      v1.3.12 — 예전에는 배율만 바꾸어 종이 왼쪽 위를 기준으로 커졌다. 그래서 두 손가락으로
      벌리면 내가 짚은 곳이 아니라 사이드(왼쪽)에서 커지며 화면이 옆으로 밀려 들어왔다(사용자 제보).
      이제 종이 위의 ‘손가락 아래 그 지점’이 그대로 손가락 아래에 남도록 스크롤을 함께 옮긴다.
      초점을 주지 않으면(＋/－ 버튼) 지금 보이는 화면의 가운데를 기준으로 한다. */
  function zoomWeekTo(z, focalClient) {
    const page = $('#wdPage');
    const scroll = $('#wdScroll');
    const zNext = clampNum(z, WEEK_ZOOM_MIN, WEEK_ZOOM_MAX);
    if (!page || !scroll) { state.weekZoom = zNext; applyWeekZoom(); return; }
    const r0 = page.getBoundingClientRect();
    let focal = focalClient;
    if (!focal) {
      const sr = scroll.getBoundingClientRect();
      focal = { x: sr.left + sr.width / 2, y: sr.top + sr.height / 2 };
    }
    const fx = focal.x - r0.left, fy = focal.y - r0.top;   // 초점 아래 종이 위 자리(지금 화면 px)
    const sl0 = scroll.scrollLeft, st0 = scroll.scrollTop;
    state.weekZoom = zNext;
    applyWeekZoom();
    const r1 = page.getBoundingClientRect();
    if (!(r0.width > 0) || !(r0.height > 0)) return;
    const kx = r1.width / r0.width, ky = r1.height / r0.height;   // 배율이 바뀐 만큼
    // 같은 종이 지점이 초점 아래 그대로 오도록 스크롤을 옮긴다 (종이 왼쪽·위 여백은 그대로).
    // 배율 변경 전 좌표 = 스크롤 + fx 이므로, 바뀐 뒤에는 그 값에 kx 를 곱한 자리에서 fx 를 뺀다.
    scroll.scrollLeft = Math.max(0, sl0 + fx * (kx - 1));
    scroll.scrollTop = Math.max(0, st0 + fy * (ky - 1));
  }

  function stepWeekZoom(dir) {
    const zs = WEEK_ZOOMS;
    let idx = zs.findIndex(z => z >= (state.weekZoom || 1) - 0.01);
    if (idx < 0) idx = 0;
    const next = Math.max(0, Math.min(zs.length - 1, idx + dir));
    zoomWeekTo(zs[next], null);          // 지금 보이는 화면 가운데를 기준으로 (v1.3.12)
  }

  /** 화면을 돌리거나 창 크기가 바뀌면 종이 폭·메모 글자 크기를 다시 맞춘다.
      (세로로 그린 폭이 그대로 남아 가로 화면에서도 세로 화면처럼 보이던 문제 — v1.1.6) */
  let relayoutTimer = 0;
  function relayout() {
    if (state.view === 'week' && state.weekMode === 'diary') applyWeekZoom();
    // 일간 메모 칸은 폭이 바뀌면 글자 크기도 다시 맞춘다 — 한 줄 글자 수를 주간 칸과 똑같이 (v1.3.5)
    if (state.view === 'day') {
      fitMemoInput();
      const m = $('#memoInput');
      if (m) { m.style.height = 'auto'; m.style.height = Math.max(150, m.scrollHeight + 4) + 'px'; }
    }
    // 회전·창 크기 변화 뒤 사진을 지금 칸 크기에 다시 앉힌다 (v1.3.2)
    if (state.view === 'week' && state.weekMode === 'diary') {
      const host = $('#wdPage');
      if (host) syncPhotoHeights(host);
    }
    if (state.view === 'memo' && state.memo.rec) {
      // 글상자 글자는 캔버스 높이에 맞춰 크기를 정하므로 회전 뒤에 다시 계산한다
      $$('#memoCanvas .mm-item').forEach(el => {
        const item = state.memo.rec.items.find(i => i.id === el.dataset.id);
        if (item) applyMemoGeom(el, item);
      });
    }
  }
  function scheduleRelayout() {
    // 회전 직후에는 WebView 폭이 아직 확정되지 않을 수 있어 두 번 맞춘다
    if (relayoutTimer) clearTimeout(relayoutTimer);
    relayoutTimer = setTimeout(() => { relayoutTimer = 0; relayout(); }, 60);
    setTimeout(relayout, 380);
  }
  window.addEventListener('resize', scheduleRelayout);
  window.addEventListener('orientationchange', scheduleRelayout);
  if (window.matchMedia) {
    try {
      const mq = window.matchMedia('(orientation: landscape)');
      if (mq.addEventListener) mq.addEventListener('change', scheduleRelayout);
      else if (mq.addListener) mq.addListener(scheduleRelayout);
    } catch (e) { /* 무시 */ }
  }
  /** 두 손가락으로 벌려 확대 (모바일) — 손가락 사이 중간점이 제자리에 머물게 (v1.3.12)
      · 배율은 두 손가락 사이 거리 비율로 바꾸고, 그 순간의 중간점 아래 종이 지점을 고정한다
      · 두 손가락이 함께 움직이면(핀치 중 팬) 종이가 손가락을 따라 움직인다
      · 확대 끝에서 배율을 1~3 사이로 자르고, 손을 땐 뒤 흔들림 없이 두 자리로 반올림한다 */
  function bindWeekPinch() {
    const el = $('#wdScroll');
    if (!el || el.dataset.pinch === '1') return;
    el.dataset.pinch = '1';
    let active = false, base = 1, dist0 = 0, lastMid = null, moved = false;
    const dist = t => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
    const midOf = t => ({ x: (t[0].clientX + t[1].clientX) / 2, y: (t[0].clientY + t[1].clientY) / 2 });
    el.addEventListener('touchstart', e => {
      if (e.touches.length === 2) {
        active = true; moved = false;
        dist0 = dist(e.touches); base = state.weekZoom || 1;
        lastMid = midOf(e.touches);
      }
    }, { passive: true });
    el.addEventListener('touchmove', e => {
      if (!active || e.touches.length !== 2 || !dist0) return;
      e.preventDefault();
      const m = midOf(e.touches);
      // 1) 두 손가락이 함께 움직인 만큼 종이도 따라 옮긴다 (확대 중 팬)
      const dx = m.x - lastMid.x, dy = m.y - lastMid.y;
      if (Math.abs(dx) > 0.01 || Math.abs(dy) > 0.01) {
        const maxX = Math.max(0, el.scrollWidth - el.clientWidth);
        const maxY = Math.max(0, el.scrollHeight - el.clientHeight);
        el.scrollLeft = clampNum(el.scrollLeft - dx, 0, maxX);
        el.scrollTop = clampNum(el.scrollTop - dy, 0, maxY);
        lastMid = m;
        moved = true;
      }
      // 2) 손가락 중간점 아래의 종이 지점을 고정한 채 배율을 바꾼다
      const z = clampNum(base * dist(e.touches) / dist0, WEEK_ZOOM_MIN, WEEK_ZOOM_MAX);
      if (Math.abs(z - (state.weekZoom || 1)) > 0.002) {
        zoomWeekTo(z, m);
        moved = true;
      }
    }, { passive: false });
    el.addEventListener('touchend', e => {
      if (!active) return;
      if (e.touches && e.touches.length >= 2) return;    // 한 손가락을 떼고 다시 짚은 경우
      active = false; dist0 = 0; lastMid = null;
      if (!moved) return;
      const z = Math.round((state.weekZoom || 1) * 100) / 100;
      if (Math.abs(z - (state.weekZoom || 1)) > 0.0001) { state.weekZoom = z; applyWeekZoom(); }
      moved = false;
    });
  }
  /** 주간 보기 방식(다이어리/목록) 단추 상태 */
  function paintWeekMode() {
    $$('#weekModeSeg .seg-btn').forEach(b => {
      const on = b.dataset.weekmode === state.weekMode;
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  }

  /* ---------------- 월별 메모 (자유 배치 캔버스) ----------------
     굿노트처럼 가로 A4 비율의 캔버스 위에 관리비 영수증 · 급여명세서 ·
     자산현황 캡처를 올려 놓고, 손으로 끌어 자리(x, y)와 크기(w, h)를 바꾼다.
     좌표는 캔버스 대비 백분율이라 1년 PDF의 가로 A4 장에 그대로 찍힌다. */
  let memoLoadSeq = 0;
  let memoSaveTimer = 0;

  function memoNextZ(rec) {
    return rec.items.reduce((mx, it) => Math.max(mx, Number(it.z) || 0), 0) + 1;
  }
  function memoNoteFont(item) {
    const stage = $('#memoStage');
    const h = stage ? stage.getBoundingClientRect().height : 280;
    return Math.max(9, Math.min(22, (item.h / 100) * h * 0.24)) + 'px';
  }
  function applyMemoGeom(el, item) {
    el.style.left = item.x + '%';
    el.style.top = item.y + '%';
    el.style.width = item.w + '%';
    el.style.height = item.h + '%';
    el.style.zIndex = String(item.z || 1);
    if (item.type === 'note') el.style.fontSize = memoNoteFont(item);
  }
  function clampMemoItem(item) {
    item.w = clampNum(item.w, MEMO_MIN_W, 100);
    item.h = clampNum(item.h, MEMO_MIN_H, 100);
    if (item.w > 100) item.w = 100;
    if (item.h > 100) item.h = 100;
    item.x = clampNum(item.x, 0, 100 - item.w);
    item.y = clampNum(item.y, 0, 100 - item.h);
  }

  /** 그 달 화면을 그린다 — 월 버튼 12개 + 캔버스 + 저장된 배치 */
  async function renderMemo() {
    const seq = ++memoLoadSeq;
    const key = state.memoMonth;
    const ym = memoYearMonth(key);
    const pills = $('#memoMonths');
    pills.innerHTML = '';
    for (let m = 1; m <= 12; m++) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'memo-pill' + (m === ym.month ? ' on' : '');
      b.dataset.month = String(m);
      b.textContent = `${m}월 메모`;
      b.addEventListener('click', () => {
        if (state.memoMonth === `${ym.year}-${pad(m)}`) return;
        state.memoMonth = `${ym.year}-${pad(m)}`;
        state.memo.sel = null;
        renderMemo();
      });
      pills.appendChild(b);
    }
    $('#memoStageTitle').innerHTML = `<b>${ym.month}</b>월 메모`;
    $('#memoStageYear').textContent = String(ym.year);

    const rec = await getMemo(key);
    if (seq !== memoLoadSeq || state.view !== 'memo' || state.memoMonth !== key) return;   // 그 사이 달을 옮겼다
    if (!state.memo.rec || state.memo.rec.month !== key) state.memo.sel = null;
    state.memo.rec = rec;
    $('#memoLineInput').value = rec.note || '';
    await paintMemo();
    const on = pills.querySelector('.memo-pill.on');
    if (on) {
      // 고른 달이 늘 온전히 보이게 — 양 끝에서도 잘리지 않도록 직접 맞춘다 (v1.6.0)
      const target = on.offsetLeft - (pills.clientWidth - on.offsetWidth) / 2;
      pills.scrollLeft = Math.max(0, Math.min(pills.scrollWidth - pills.clientWidth, target));
    }
    updateHeader();
  }

  async function paintMemo() {
    const rec = state.memo.rec;
    if (!rec) return;
    const canvas = $('#memoCanvas');
    canvas.innerHTML = '';
    if (!rec.items.length) {
      const e = document.createElement('div');
      e.className = 'memo-empty';
      e.id = 'memoEmpty';
      e.innerHTML = '관리비 영수증 · 급여명세서 · 자산현황 캡처를 올리고<br>손으로 끌어 원하는 곳에 놓아 보세요.';
      canvas.appendChild(e);
    }
    const sorted = rec.items.slice().sort((a, b) => (a.z || 1) - (b.z || 1));
    for (const item of sorted) canvas.appendChild(await buildMemoItem(item));
    if (state.memo.sel && !rec.items.some(i => i.id === state.memo.sel)) state.memo.sel = null;
    paintMemoPhotoMode();          // 사진 배치 중이면 선택 표시·툴바·버튼 글자를 되살린다 (v1.2.2)
    const photos = rec.items.filter(i => i.type === 'photo').length;
    const notes = rec.items.length - photos;
    $('#memoCount').textContent = rec.items.length ? `사진 ${photos}장 · 글상자 ${notes}개` : '아직 비어 있음';
    await paintMemoLegacy();
  }

  async function buildMemoItem(item) {
    const el = document.createElement('div');
    el.className = 'mm-item mm-' + item.type + (state.memo.sel === item.id ? ' sel' : '');
    el.dataset.id = item.id;
    el.dataset.type = item.type;
    applyMemoGeom(el, item);

    if (item.type === 'photo') {
      const u = await photoUrl(item.photoId, false);
      el.innerHTML = `<img src="${u || ''}" alt="첨부 사진" draggable="false"><span class="mm-handle" aria-label="크기 조절"></span>` +
        `<button type="button" class="mm-del" aria-label="사진 삭제" title="삭제">✕</button>`;
      const img = el.querySelector('img');
      img.addEventListener('dragstart', e => e.preventDefault());
      // 사진 실제 비율과 상자 비율이 다르면(예전에 잘라 둔 사진) 그 자리에서 상자를 맞춘다 — 테두리 안 여백 0
      const fitToReal = () => {
        const nw = img.naturalWidth || 0, nh = img.naturalHeight || 0;
        if (!nw || !nh) return;
        const ar = nw / nh;
        if (Math.abs(ar - (Number(item.ar) || 0)) <= ar * 0.005) return;
        item.ar = ar;
        fitMemoPhotoBox(item);
        clampMemoItem(item);
        applyMemoGeom(el, item);
        scheduleMemoSave();
      };
      img.addEventListener('load', fitToReal);
      if (img.complete && img.naturalWidth) fitToReal();
      const del = el.querySelector('.mm-del');
      del.addEventListener('pointerdown', e => e.stopPropagation());
      del.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); deleteMemoPhoto(item); });
    } else {
      // 글상자 — 위쪽 ‘⠿ 옮기기’ 띠 없이 메모 글만 보인다 (v1.2.0).
      // 글자 영역을 5px 넘게 그으면 상자가 옮겨지고, 톡 누르면 글자를 고친다.
      el.innerHTML = `<div class="mm-note-text" contenteditable="true" spellcheck="false"></div>` +
        `<span class="mm-handle" aria-label="크기 조절"></span>`;
      const textEl = el.querySelector('.mm-note-text');
      textEl.textContent = item.text || '';
      // 글자 영역을 살짝 그으면 글자 선택 대신 글상자를 끈다 (톡 = 글자 고치기)
      textEl.addEventListener('pointerdown', e => memoNoteTextDown(e, item, textEl));
      textEl.addEventListener('input', () => {
        item.text = textEl.textContent;
        scheduleMemoSave();
      });
      textEl.addEventListener('focus', () => selectMemoItem(item.id));
    }

    el.addEventListener('pointerdown', ev => {
      if (ev.button !== undefined && ev.button !== 0) return;
      const onHandle = !!(ev.target.closest && ev.target.closest('.mm-handle'));
      const wasSel = state.memo.sel === item.id;
      const already = wasSel && (Date.now() - (state.memo.selAt || 0)) < 700;
      // v1.2.2 — 사진 배치가 꺼져 있으면 캔버스는 종이다: 선택·이동·크기 조절을 받지 않고
      // 손가락은 그대로 스크롤·확대로 흘려보낸다 (preventDefault 도 하지 않는다)
      if (!state.memo.photoMode) return;
      if (!onHandle && ev.target.closest && ev.target.closest('.mm-note-text')) {
        return;                       // 글자 영역은 memoNoteTextDown 이 직접 다룬다
      }
      ev.preventDefault();
      selectMemoItem(item.id);   // v1.7.5 — 선택과 끌기를 한 번의 터치로
      memoDragStart(ev, item, onHandle ? 'resize' : 'move', already);
    });
    return el;
  }

  /** 글자 고치기로 들어가기 — 커서를 끝에 두고 바로 입력할 수 있게 */
  function focusNoteText(item, textEl) {
    if (!textEl) textEl = $('#memoCanvas .mm-item[data-id="' + item.id + '"] .mm-note-text');
    if (!textEl) return;
    selectMemoItem(item.id);
    try { textEl.focus({ preventScroll: true }); } catch (e) { textEl.focus(); }
    try {
      const r = document.createRange();
      r.selectNodeContents(textEl);
      r.collapse(false);
      const s = window.getSelection();
      s.removeAllRanges();
      s.addRange(r);
    } catch (e) { /* 선택 실패해도 입력은 된다 */ }
  }

  /** 글자 영역 포인터 — 선택된 상자를 5px 넘게 그으면 옮기고, 톡이면 글자를 고친다 (v1.1.8)
      v1.2.1: 선택되지 않은 상자는 먼저 선택만 하고, 미선택 상태에서는 끌어도 움직이지 않는다. */
  function memoNoteTextDown(ev, item, textEl) {
    if (ev.button !== undefined && ev.button !== 0) return;
    if (!state.memo.photoMode) return;        // 종이 보기에서는 글자 고치기·이동 없음 (v1.2.2)
    const wasSel = state.memo.sel === item.id;
    if (!wasSel) selectMemoItem(item.id);   // v1.7.5 — 끌면 바로 이동, 톡이면 선택만
    const sx = ev.clientX, sy = ev.clientY;
    let dragging = false;
    const cleanup = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };
    const onMove = e => {
      if (dragging) return;
      if (Math.hypot(e.clientX - sx, e.clientY - sy) < 5) return;
      dragging = true;
      cleanup();
      try { textEl.blur(); } catch (err) { /* 무시 */ }
      try { const sel = window.getSelection(); if (sel) sel.removeAllRanges(); } catch (err) { /* 무시 */ }
      selectMemoItem(item.id);
      memoDragStart({ clientX: sx, clientY: sy, button: 0,
        preventDefault() { /* 이미 시작된 포인터다 */ }, stopPropagation() { /* 위임 중지 */ } }, item, 'move', false);
    };
    const onUp = () => { cleanup(); if (!dragging && !wasSel) selectMemoItem(item.id); };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  }

  function selectedMemoItem() {
    const rec = state.memo.rec;
    if (!rec || !state.memo.sel) return null;
    return rec.items.find(i => i.id === state.memo.sel) || null;
  }
  function selectMemoItem(id) {
    // v1.2.2 — 사진 배치가 꺼져 있으면(종이처럼 보는 화면) 아무것도 선택되지 않는다
    if (!state.memo.photoMode) {
      state.memo.sel = null;
      markMemoSelection();
      updateMemoTools();
      return;
    }
    state.memo.sel = id || null;
    state.memo.selAt = Date.now();
    markMemoSelection();
    updateMemoTools();
  }
  function markMemoSelection() {
    $$('#memoCanvas .mm-item').forEach(el => el.classList.toggle('sel', el.dataset.id === state.memo.sel));
  }
  function updateMemoTools() {
    const sel = selectedMemoItem();
    const has = !!sel;
    ['#mmSizeDown', '#mmSizeUp', '#mmFront', '#mmDelete'].forEach(id => {
      const b = $(id);
      if (b) b.disabled = !has;
    });
    const cropBtn = $('#mmCrop');
    if (cropBtn) cropBtn.disabled = !(sel && sel.type === 'photo');
    const editBtn = $('#mmEdit');
    if (editBtn) editBtn.disabled = !(sel && sel.type === 'note');
    const label = $('#mmSelLabel');
    if (label) label.textContent = has ? (sel.type === 'photo' ? '사진 선택됨' : '글상자 선택됨') : '사진·글상자를 눌러 선택';
  }
  function refreshMemoItemEl(item) {
    const el = $('#memoCanvas .mm-item[data-id="' + item.id + '"]');
    if (el) applyMemoGeom(el, item);
  }

  /* v1.2.2 — 월별 메모의 ‘사진 배치’ 모드
     꺼짐(기본) = 종이처럼 보는 화면. 사진·글상자는 터치·드래그로 선택·이동·크기 조절이
       전혀 되지 않고, ✕ 삭제·선택 테두리·모서리 손잡이·아래 편집 툴바도 숨긴다.
     켜짐 = v1.2.1 규칙 그대로. 미선택 항목은 첫 터치에 선택만, 선택된 항목만 이동·크기 조절. */
  function setMemoPhotoMode(on) {
    const next = !!on;
    state.memo.photoMode = next;
    if (!next) { state.memo.sel = null; state.memo.selAt = 0; }
    paintMemoPhotoMode();
    if (next) toast('사진·글상자를 눌러 선택한 뒤 끌어 옮기고, 모서리를 끌면 크기가 바뀝니다 · 완료를 누르면 종이 보기로 돌아갑니다', 3800);
  }
  /** 다시 그린 뒤에도 모드 표시(클래스·버튼 글자·안내문)를 맞춘다 */
  function paintMemoPhotoMode() {
    const host = $('#memoView');
    if (host) host.classList.toggle('edit-mode', !!state.memo.photoMode);
    const btn = $('#memoPhotoMode');
    if (btn) {
      btn.setAttribute('aria-pressed', state.memo.photoMode ? 'true' : 'false');
      btn.classList.toggle('solid', !!state.memo.photoMode);
      btn.textContent = state.memo.photoMode ? '🖼️ 배치 중' : '🖼️ 사진 배치';
    }
    const hint = $('#memoHint');
    if (hint) {
      hint.textContent = state.memo.photoMode
        ? '사진·글상자를 눌러 선택한 뒤 끌어 옮기고, 모서리를 끌면 크기 조절 · ✕ 삭제 · 완료로 종이 보기'
        : '종이처럼 보는 화면입니다 · 🖼️ 사진 배치를 켜면 옮기고 크기를 바꿉니다';
    }
    markMemoSelection();
    updateMemoTools();
  }

  /** 손가락·마우스로 끌기 (Pointer Events — 터치와 마우스를 같이 받는다)
      선택된 항목만 옮긴다 — 미선택 항목이면 고르기만 하고 끝낸다 (v1.2.1) */
  function memoDragStart(ev, item, mode, wasSelected) {
    const rec = state.memo.rec;
    const canvas = $('#memoCanvas');
    if (!rec || !canvas) return;
    if (!state.memo.photoMode) return;        // 종이 보기에서는 끌기 자체를 받지 않는다 (v1.2.2)
    if (state.memo.sel !== item.id) { selectMemoItem(item.id); return; }
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const sx = ev.clientX, sy = ev.clientY;
    const st = { x: item.x, y: item.y, w: item.w, h: item.h };
    let moved = false;
    let raf = 0;
    const paint = () => { raf = 0; refreshMemoItemEl(item); };
    const onMove = e => {
      const dxPx = e.clientX - sx, dyPx = e.clientY - sy;
      if (!moved && Math.sqrt(dxPx * dxPx + dyPx * dyPx) < 4) return;
      moved = true;
      const dx = dxPx / box.width * 100;
      const dy = dyPx / box.height * 100;
      if (mode === 'move') {
        item.x = st.x + dx;
        item.y = st.y + dy;
      } else {
        const w = clampNum(st.w + dx, MEMO_MIN_W, 100 - item.x);
        item.w = w;
        if (item.type === 'photo') item.h = w * MEMO_RATIO / (item.ar || 0.75);
        else item.h = clampNum(st.h + dy, MEMO_MIN_H, 100 - item.y);
      }
      clampMemoItem(item);
      if (!raf) raf = requestAnimationFrame(paint);
    };
    const finish = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', finish);
      window.removeEventListener('pointercancel', finish);
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      if (moved) {
        refreshMemoItemEl(item);
        scheduleMemoSave(0);
      } else if (wasSelected) {
        openMemoLightbox(item);       // 이미 선택된 사진을 다시 누르면 크게 보기
      }
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', finish);
  }

  function scheduleMemoSave(delay) {
    const rec = state.memo.rec;
    if (!rec) return;
    clearTimeout(memoSaveTimer);
    memoSaveTimer = setTimeout(() => {
      memoSaveTimer = 0;
      putMemo(rec).catch(() => { /* 저장 실패는 다음 입력에서 다시 시도된다 */ });
    }, delay == null ? 350 : delay);
  }

  function scaleSelectedMemoItem(factor) {
    const item = selectedMemoItem();
    if (!item) return;
    const cx = item.x + item.w / 2, cy = item.y + item.h / 2;
    let w = item.w * factor;
    let h;
    if (item.type === 'photo') {
      h = w * MEMO_RATIO / (item.ar || 0.75);
    } else {
      h = item.h * factor;
    }
    if (w > 100) { w = 100; if (item.type === 'photo') h = w * MEMO_RATIO / (item.ar || 0.75); }
    if (h > 100) { h = 100; if (item.type === 'photo') w = h * (item.ar || 0.75) / MEMO_RATIO; }
    item.w = Math.max(MEMO_MIN_W, w);
    item.h = Math.max(MEMO_MIN_H, h);
    item.x = cx - item.w / 2;
    item.y = cy - item.h / 2;
    clampMemoItem(item);
    refreshMemoItemEl(item);
    scheduleMemoSave(0);
  }

  function bringSelectedMemoFront() {
    const rec = state.memo.rec;
    const item = selectedMemoItem();
    if (!rec || !item) return;
    item.z = memoNextZ(rec);
    refreshMemoItemEl(item);
    scheduleMemoSave(0);
    toast('맨 앞으로 가져왔습니다', 1600);
  }

  async function deleteSelectedMemoItem() {
    const rec = state.memo.rec;
    const item = selectedMemoItem();
    if (!rec || !item) return;
    if (item.type === 'photo') { await deleteMemoPhoto(item); return; }   // 사진은 원본까지 지운다
    rec.items = rec.items.filter(i => i.id !== item.id);
    state.memo.sel = null;
    await putMemo(rec);
    await paintMemo();
    updateMemoTools();
    toast('글상자를 지웠습니다');
  }

  async function addMemoPhotos(files) {
    const rec = state.memo.rec;
    const list = Array.from(files || []).filter(f => /^image\//.test(f.type));
    if (!rec || !list.length) return;
    busy(true, `사진 ${list.length}장 저장 중…`);
    let added = 0;
    try {
      for (const f of list) {
        const meta = await importPhotoFile(f, rec.month, 'memo');
        const ar = (meta.w && meta.h) ? meta.w / meta.h : 0.75;
        let h = 46, w = h * ar / MEMO_RATIO;
        if (w > 68) { w = 68; h = w * MEMO_RATIO / ar; }
        if (h > 62) { h = 62; w = h * ar / MEMO_RATIO; }
        const n = rec.items.length;
        rec.items.push({
          id: newId(), type: 'photo', photoId: meta.id, ar: ar,
          x: clampNum(4 + (n % 4) * 16, 0, 100 - w),
          y: clampNum(6 + (n % 3) * 14, 0, 100 - h),
          w: w, h: h, z: memoNextZ(rec)
        });
        added++;
      }
      await putMemo(rec);
      revokeAll();
      // v1.2.2 — 방금 올린 사진을 바로 옮길 수 있도록 사진 배치를 저절로 켜 준다
      if (added) state.memo.photoMode = true;
      await paintMemo();
      updateMemoTools();
      toast(`사진 ${added}장을 올렸습니다 · 배치 중 — 사진을 눌러 선택한 뒤 끌어서 자리를 옮기세요`, 3200);
    } catch (err) {
      toast('사진 저장 실패: ' + err.message, 4000);
    } finally { busy(false); }
  }

  async function addMemoNote() {
    const rec = state.memo.rec;
    if (!rec) return;
    const item = {
      id: newId(), type: 'note', text: '메모', x: 38, y: 56, w: 52, h: 20, z: memoNextZ(rec)
    };
    clampMemoItem(item);
    rec.items.push(item);
    state.memo.photoMode = true;          // 새로 넣은 글상자를 바로 고칠 수 있게 배치 모드로 (v1.2.2)
    state.memo.sel = item.id;
    await putMemo(rec);
    await paintMemo();
    updateMemoTools();
    const el = $('#memoCanvas .mm-item[data-id="' + item.id + '"] .mm-note-text');
    if (el) {
      el.focus();
      try {
        const r = document.createRange();
        r.selectNodeContents(el);
        const s = window.getSelection();
        s.removeAllRanges();
        s.addRange(r);
      } catch (e) { /* 선택 실패해도 편집은 된다 */ }
    }
    toast('글상자를 추가했습니다 · 끌어서 옮기고 글자를 고치세요', 2800);
  }

  function openMemoLightbox(item) {
    const rec = state.memo.rec;
    if (!rec || !item || item.type !== 'photo') return;
    const list = rec.items.filter(i => i.type === 'photo').map(i => ({ id: i.photoId, itemId: i.id }));
    const idx = list.findIndex(x => x.itemId === item.id);
    openLightbox(list, idx < 0 ? 0 : idx, 'memo', { month: rec.month });
  }

  /** ○월 메모 장(다이어리 보기) 사진 — 그 달 메모 사진들로 크게 보기 (v1.3.3) */
  function openDiaryMemoLightbox(rec, item) {
    if (!rec || !item || item.type !== 'photo') return;
    const list = (rec.items || []).filter(i => i.type === 'photo').map(i => ({ id: i.photoId, itemId: i.id }));
    const idx = list.findIndex(x => x.itemId === item.id);
    openLightbox(list, idx < 0 ? 0 : idx, 'diaryMemo', { month: rec.month });
  }
  /** ○월 메모 장 사진을 크게 보기에서 지운다 — 기록·사진을 함께 지우고 [되돌리기]로 살린다 */
  async function deleteDiaryMemoPhoto(item) {
    const rec = diaryMemoRec();
    if (!rec || !item) return;
    const idx = (rec.items || []).findIndex(i => i.id === item.id);
    rec.items = rec.items.filter(i => i.id !== item.id);
    state.photoSel = null;
    await putMemo(rec);
    closeLightbox();
    await removePhotoNow(item.photoId, async () => {
      rec.items.splice(Math.min(Math.max(idx, 0), rec.items.length), 0, item);
      await putMemo(rec);
      await renderDiaryMemo();
    }, () => renderDiaryMemo());
  }

  /** 예전 ‘월별 정산 · 자료 보관함’의 금액·메모는 지우지 않고 아래에 함께 보여 준다 */
  async function paintMemoLegacy() {
    const host = $('#memoLegacy');
    if (!host) return;
    let legacy = null;
    try { legacy = await getMonth(state.memoMonth); } catch (e) { legacy = null; }
    const rows = ((legacy && legacy.items) || []).filter(it => it.amount || it.memo);
    const rec = state.memo.rec;
    const moved = rec && rec.migratedFrom === 'archive' ? (rec.migratedCount || rec.items.length) : 0;
    if (!rows.length && !moved) {
      host.classList.add('hidden');
      host.innerHTML = '';
      return;
    }
    host.classList.remove('hidden');
    host.innerHTML = `<div class="ml-head">🗂️ 예전 ‘월별 정산’ 기록</div>` +
      rows.map(it => `<div class="ml-row"><span class="ml-t">${esc(it.title)}</span>` +
        `<b>${esc(it.amount || '')}</b><span class="ml-m">${esc(it.memo || '')}</span></div>`).join('') +
      (moved ? `<div class="ml-note">예전 보관함 사진 ${moved}장을 이 캔버스로 옮겨 두었습니다.</div>` : '');
  }

  function toggleMemoZoom() {
    const box = $('#memoScroll');
    const on = box.classList.toggle('zoom');
    const btn = $('#memoZoom');
    if (btn) {
      btn.textContent = on ? '축소' : '확대';
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }

  /* ---------------- 일간 화면 ---------------- */
  async function openDay(dateStr) {
    const seq = ++dayLoad.seq;
    // 옮기기 전에 적던 값은 그 날짜에 마저 저장하고, 포커스·지연 저장을 정리한다
    commitFocusedInput();
    flushDayEdits();
    closeJournalEditor();                 // 다른 날로 오면 이전 날짜의 일지 편집은 접는다 (v1.5.9)
    state.day = dateStr;
    const data = await getDay(dateStr);
    if (seq !== dayLoad.seq) return;          // 그 사이 다른 날짜로 옮겼다 — 늦게 온 옛 결과는 버린다
    state.dayData = data;
    await setView('day', { silent: state.view === 'day' });
    if (seq !== dayLoad.seq) return;
    const sc = $('#dayScroll');
    const views = $('#views');
    if (views) views.scrollTop = 0;
    if (sc) sc.scrollTop = 0;
  }
  async function renderDay() {
    const wantDate = state.day;
    if (!state.dayData || state.dayData.date !== wantDate) {
      const loaded = await getDay(wantDate);
      if (state.day !== wantDate) return;     // 읽는 사이 날짜가 또 바뀌었다
      state.dayData = loaded;
    }
    const day = state.dayData;
    if (!day || day.date !== state.day) return;   // 화면 날짜와 기록이 어긋나면 그리지 않는다
    paintDayFields();                             // 📋 꺼 둔 항목은 카드를 숨긴다 (v1.5.9)

    // 날씨
    const wrow = $('#weatherRow');
    wrow.innerHTML = WEATHERS.map(w =>
      `<button class="w-btn${day.weather === w.k ? ' on' : ''}" data-w="${w.k}"><span class="e">${w.e}</span>${w.label}</button>`
    ).join('');
    $$('.w-btn', wrow).forEach(b => b.addEventListener('click', async () => {
      day.weather = day.weather === b.dataset.w ? null : b.dataset.w;
      await putDay(day);
      renderDay();
    }));
    $('#tempInput').value = day.temp || '';

    // 근무
    const srow = $('#shiftRow');
    // 선택 버튼은 6종 — 다만 예전 기록이 야간·병가면 그 값도 함께 보여 준다(끌 수 있게)
    const shiftKeys = SHIFT_CHOICES.slice();
    if (day.shift && shiftKeys.indexOf(day.shift) < 0 && SHIFTS[day.shift]) shiftKeys.push(day.shift);
    srow.innerHTML = shiftKeys.map(k => {
      const s = SHIFTS[k];
      return `<button class="s-btn ${s.cls}${day.shift === k ? ' on' : ''}" data-s="${k}">${s.label}</button>`;
    }).join('');
    $$('.s-btn', srow).forEach(b => b.addEventListener('click', async () => {
      day.shift = day.shift === b.dataset.s ? null : b.dataset.s;
      await putDay(day);
      renderDay();
    }));

    renderMeds(day);
    renderMeals(day);
    renderMood(day);
    await renderEv(day);
    await renderAccount(day);

    // 스케줄
    const list = (day.schedules || []).slice().sort((a, b) => (a.time || '').localeCompare(b.time || ''));
    const host = $('#scheduleList');
    if (!list.length) {
      host.innerHTML = `<div class="sch-empty">아직 일정이 없습니다. ‘＋ 일정’으로 추가하세요.</div>`;
    } else {
      host.innerHTML = list.map(s => `
        <div class="sch-item${s.done ? ' done' : ''}" data-id="${s.id}">
          <button class="box" data-act="toggle" aria-label="완료">✓</button>
          <span class="sch-time">${esc(s.time || '—')}</span>
          <span class="sch-title">${esc(s.title)}</span>
          ${(s.src === 'google' || s.src === 'icsurl') ? '<span class="sch-src">캘린더</span>' : ''}
          <button class="sch-del" data-act="del" aria-label="삭제">✕</button>
        </div>`).join('');
      $$('.sch-item', host).forEach(row => {
        const id = row.dataset.id;
        row.querySelector('[data-act="toggle"]').addEventListener('click', async e => {
          e.stopPropagation();
          const it = day.schedules.find(x => x.id === id);
          if (it) { it.done = !it.done; await putDay(day); renderDay(); }
        });
        row.querySelector('[data-act="del"]').addEventListener('click', async e => {
          e.stopPropagation();
          day.schedules = day.schedules.filter(x => x.id !== id);
          await putDay(day);
          renderDay();
        });
      });
    }

    // 메모
    const memo = $('#memoInput');
    if (document.activeElement !== memo && memo.value !== (day.memo || '')) memo.value = day.memo || '';
    fitMemoInput();                    // 한 줄 글자 수를 주간·PDF 칸과 같게 (v1.3.5)
    memo.style.height = 'auto';
    memo.style.height = Math.max(150, memo.scrollHeight + 4) + 'px';

    await renderPhotoGrid(day);
    paintDayDraw(day);                     // ✍️ 손글씨 카드 (v1.5.7)
    renderJournal(day);                    // 📔 일일일지 목록 (v1.5.9)
    $('#memoState').textContent = day.updatedAt ? '자동 저장 · ' + timeAgo(day.updatedAt) : '자동 저장';
    updateHeader();
  }
  /** 일간 화면의 손글씨 카드 — 주간 종이의 그날 칸과 같은 그림을 보여 준다 (v1.5.7) */
  function paintDayDraw(day) {
    const cv = $('#dayDrawCanvas');
    if (!cv) return;
    const wrap = $('#dayDrawWrap');
    const empty = $('#dayDrawEmpty');
    const stateEl = $('#dayDrawState');
    const rec = day || state.dayData;
    const draw = rec ? normalizeDraw(rec.draw) : null;
    const ar = (draw && draw.ar > 0.1) ? draw.ar : 0.68;
    const w = Math.max(160, Math.round((wrap && wrap.clientWidth) || 300) - 2);
    // 그림이 없을 때는 작은 안내 상자만, 있을 때는 그림의 가로:세로 그대로
    const h = draw ? Math.max(120, Math.round(w / ar)) : 132;
    const scale = Math.min(3, Math.max(1.5, 760 / Math.max(w, h)));
    cv.width = Math.round(w * scale);
    cv.height = Math.round(h * scale);
    cv.style.width = '100%';
    cv.style.height = h + 'px';
    renderDraw(cv.getContext('2d'), draw, cv.width, cv.height);
    if (empty) empty.classList.toggle('hidden', !!draw);
    const btn = $('#dayDrawBtn');
    if (btn) btn.textContent = draw ? '✍️ 고쳐 쓰기' : '✍️ 그리기';
    if (stateEl) stateEl.textContent = draw ? '주간 종이와 같은 그림' : '없음';
  }

  /* ============================================================
     📔 일일일지 (v1.5.9)
     — 하루 일과 메모(#memoInput)는 그대로 두고, 시간·제목·내용을 가진
       일지 항목을 여러 개 쌓고 하나씩 지우거나 그날 일지를 통째로 비운다.
     — 저장 모양은 day.journal = [{id, time, title, text, at}] 하나뿐이라
       주간 종이·한 달/1년 PDF·JSON 백업·드라이브 동기화가 그대로 따라온다.
     ============================================================ */
  const jnState = { editingId: null };
  function renderJournal(day) {
    const host = $('#journalList');
    if (!host) return;
    const list = journalOf(day);
    if (!list.length) {
      host.innerHTML = `<div class="jn-empty">아직 적은 일지가 없습니다. ‘＋ 일지’로 시간과 내용을 남겨 보세요.</div>`;
    } else {
      host.innerHTML = list.map(it => `
        <div class="jn-item" data-id="${esc(it.id)}">
          <span class="jn-time">${it.time ? esc(it.time) : '—'}</span>
          <span class="jn-body">
            ${it.title ? `<b class="jn-title">${esc(it.title)}</b>` : ''}
            ${it.text ? `<span class="jn-text">${esc(it.text)}</span>` : ''}
          </span>
          <button type="button" class="jn-del" data-act="del" aria-label="이 일지 지우기">✕</button>
        </div>`).join('');
      $$('.jn-item', host).forEach(row => {
        const id = row.dataset.id;
        row.querySelector('[data-act="del"]').addEventListener('click', async e => {
          e.stopPropagation();
          await deleteJournalEntry(id);
        });
        row.addEventListener('click', () => openJournalEditor(id));
      });
    }
    const st = $('#journalState');
    if (st) st.textContent = list.length ? `${list.length}개 · 자동 저장` : '자동 저장';
  }
  function openJournalEditor(id) {
    const day = state.dayData;
    const box = $('#journalEditor');
    if (!day || !box) return;
    jnState.editingId = id || null;
    const it = id ? journalOf(day).find(x => x.id === id) : null;
    $('#jnTime').value = it ? (it.time || '') : nowHM();
    $('#jnTitle').value = it ? (it.title || '') : '';
    $('#jnText').value = it ? (it.text || '') : '';
    box.classList.remove('hidden');
    const saveBtn = $('#jnSave');
    if (saveBtn) saveBtn.textContent = it ? '고치기' : '추가';
    setTimeout(() => { try { $('#jnTitle').focus(); } catch (e) { /* 무시 */ } }, 30);
  }
  function closeJournalEditor() {
    jnState.editingId = null;
    const box = $('#journalEditor');
    if (box) box.classList.add('hidden');
  }
  async function saveJournalEntry() {
    const day = state.dayData;
    if (!day) return;
    const editing = !!jnState.editingId;
    const time = normalizeHM($('#jnTime').value);
    const title = ($('#jnTitle').value || '').trim().slice(0, 120);
    const text = ($('#jnText').value || '').trim().slice(0, 4000);
    if (!title && !text) { toast('제목이나 내용을 하나는 적어 주세요', 2600); return; }
    const list = journalOf(day).map(x => Object.assign({}, x));
    if (editing) {
      const it = list.find(x => x.id === jnState.editingId);
      if (it) { it.time = time; it.title = title; it.text = text; it.at = it.at || Date.now(); }
    } else {
      list.push({ id: newId(), time: time, title: title, text: text, at: Date.now() });
    }
    day.journal = normalizeJournal(list);
    day.updatedAt = Date.now();
    await putDay(day);
    closeJournalEditor();
    renderDay();
    toast(editing ? '일지를 고쳤습니다' : '일지를 남겼습니다', 2200);
  }
  async function deleteJournalEntry(id) {
    const day = state.dayData;
    if (!day) return;
    const before = journalOf(day).slice();
    const gone = before.find(x => x.id === id);
    if (!gone) return;
    day.journal = before.filter(x => x.id !== id);
    day.updatedAt = Date.now();
    await putDay(day);
    renderDay();
    toastUndo('일지를 지웠습니다', async () => {
      const cur = await getDay(day.date);
      cur.journal = normalizeJournal(journalOf(cur).concat([gone]));
      cur.updatedAt = Date.now();
      await putDay(cur);
      if (state.day === day.date) { state.dayData = cur; renderDay(); }
    }, 5000);
  }
  /** 그날 일지 통째로 비우기 — ‘하루 일과 메모’는 그대로 둔다 (v1.5.9) */
  async function clearJournal() {
    const day = state.dayData;
    if (!day) return;
    const n = journalOf(day).length;
    if (!n) { toast('지울 일지가 없습니다', 2200); return; }
    const ok = await confirmDialog('일일일지 비우기', `${day.date} 에 적은 일지 ${n}개를 지웁니다. ‘하루 일과 메모’는 그대로 남습니다.`);
    if (!ok) return;
    const before = journalOf(day).slice();
    day.journal = [];
    day.updatedAt = Date.now();
    await putDay(day);
    closeJournalEditor();
    renderDay();
    toastUndo(`일지 ${n}개를 비웠습니다`, async () => {
      const cur = await getDay(day.date);
      cur.journal = normalizeJournal(before);
      cur.updatedAt = Date.now();
      await putDay(cur);
      if (state.day === day.date) { state.dayData = cur; renderDay(); }
    }, 5000);
  }
  /* ---------------- 계좌 현황 ---------------- */
  const PATCH_NAME = '누룽지_다이어리_계좌패치.json';

  function onlyDigits(v) { return String(v == null ? '' : v).replace(/[^\d]/g, ''); }
  function fmtThousands(digits) { return String(digits || '').replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
  function fmtNum(n, digits) {
    const v = Number(n) || 0;
    try {
      return v.toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    } catch (e) { return v.toFixed(digits); }
  }
  function amountNum(v) { const d = onlyDigits(v); return d ? Number(d) : null; }
  function wonText(n) { return fmtThousands(String(Math.abs(Math.round(Number(n) || 0)))) + '원'; }

  /* ---------------- ⚡ 전기차 충전 금액 (v1.2.1) ----------------
     그날 충전한 금액을 원 단위로 적어 두고, 그 달 말일(30일·31일·2월 28/29일) 날짜 칸과
     ○월 메모 장에는 그 달 합계를 작게 모아 보여 준다. 일간 화면에서는 그 달 누적을
     늘 함께 보여 주므로 달이 끝나기 전에도 이번 달에 얼마나 충전했는지 알 수 있다. */
  const evMonthCache = new Map();            // 'YYYY-MM' → { at, days } — 그 달 합계를 다시 세지 않게
  function evChargeOf(day) {
    const d = onlyDigits(day && day.evCharge);
    const v = d ? Number(d) : 0;
    return v > 0 ? v : 0;
  }
  function evWonText(n) { return fmtThousands(String(Math.round(Math.abs(Number(n) || 0)))) + '원'; }
  /** 그 달 마지막 날인가 — 11월 30일 · 12월 31일 · 2월 28/29일 */
  function isMonthEnd(dateStr) {
    const d = parseYmd(String(dateStr || ''));
    if (!d || isNaN(d.getTime())) return false;
    return d.getDate() === new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
  }
  function monthEndLabel(year, month) {
    return `${month}월 ${new Date(year, month, 0).getDate()}일`;
  }
  /** 날짜→기록 표에서 그 달 전기차 충전 합계 (금액이 있는 날만 센다) */
  function evSumOf(daysMap, year, month) {
    let sum = 0, n = 0;
    const pre = `${year}-${pad(month)}`;
    Object.keys(daysMap || {}).forEach(ds => {
      if (String(ds).slice(0, 7) !== pre) return;
      const v = evChargeOf(daysMap[ds]);
      if (v > 0) { sum += v; n++; }
    });
    return { year, month, sum, n };
  }
  async function evMonthDays(year, month) {
    const key = `${year}-${pad(month)}`;
    const hit = evMonthCache.get(key);
    if (hit && Date.now() - hit.at < 15000) return hit.days;
    const last = new Date(year, month, 0).getDate();
    const days = await getDaysRange(`${key}-01`, `${key}-${pad(last)}`);
    evMonthCache.set(key, { at: Date.now(), days });
    return days;
  }
  async function evMonthSum(year, month) { return evSumOf(await evMonthDays(year, month), year, month); }
  /** 날짜 칸 머리줄의 ⚡ 배지 — 그날 금액, 말일이면 그 달 합계 (넣은 날에만 보인다) */
  function evHeadBadge(day, prefix, monthSum, opts) {
    if (!day) return '';
    const P = prefix || 'wd';
    const full = !!(opts && opts.full);
    const end = isMonthEnd(day.date);
    if (end && monthSum && monthSum.sum > 0) {
      const word = full ? '충전 합계' : '합계';
      // v1.4.0 — 글자가 긴 ‘○월 합계’ 배지는 머리줄 오른쪽에서 잘리지 않도록 한 줄을 다 쓰고
      //   오른쪽에 붙인다 (칸 폭이 좁아도 다음 줄에 온전히 들어간다)
      return `<span class="${P}-evrow"><span class="${P}-ev total" title="${monthSum.month}월 전기차 ${word} ${evWonText(monthSum.sum)} (${monthSum.n}회)">` +
        `⚡${monthSum.month}월 ${word} ${evWonText(monthSum.sum)}</span></span>`;
    }
    const v = evChargeOf(day);
    return v > 0 ? `<span class="${P}-ev" title="전기차 충전">⚡${evWonText(v)}</span>` : '';
  }
  /** 그날의 자금현황 합계 — 퇴직연금 + ISA. 둘 다 없으면 총 자산 칸에 적힌 값. */
  function accountTotal(day) {
    const acc = (day && day.account) || {};
    const p = amountNum(acc.pension);
    const i = amountNum(acc.isa);
    if (p === null && i === null) return amountNum(acc.amount);
    return (p || 0) + (i || 0);
  }
  /** 퇴직연금 + ISA 두 칸이 모두 채워졌는지 */
  function bothFilled(day) {
    const acc = (day && day.account) || {};
    return amountNum(acc.pension) !== null && amountNum(acc.isa) !== null;
  }
  /**
   * 퇴직연금 + ISA 가 둘 다 채워지면 총 자산 칸에 합계를 자동으로 넣는다.
   *  - 사용자가 총 자산을 직접 덮어쓴 뒤에는(opts.force 없이는) 그 값을 건드리지 않는다.
   *  - 퇴직연금·ISA 를 새로 캡처·수정하면 다시 합산한다(force).
   *  - 둘 중 하나가 비면 자동으로 채워 둔 값만 지운다.
   */
  async function applyAutoSum(day, opts) {
    opts = opts || {};
    if (!day || !day.account) return false;
    const acc = day.account;
    if (!bothFilled(day)) {
      if (acc.amountAuto) {
        acc.amountAuto = false;
        acc.amount = '';
        acc.amountManual = false;
        await putDay(day);
      }
      return false;
    }
    if (!opts.force && acc.amountManual && !acc.amountAuto) return false;
    const sum = amountNum(acc.pension) + amountNum(acc.isa);
    const text = fmtThousands(String(sum));
    const changed = acc.amount !== text || !acc.amountAuto;
    acc.amount = text;
    acc.amountAuto = true;
    acc.amountManual = false;
    if (changed) await putDay(day);
    return true;
  }
  /** 총 자산 칸의 <자동 합산됨> 표시 */
  function paintAccAuto(day) {
    const el = $('#accAutoBadge');
    if (!el) return;
    const on = !!(day && day.account && day.account.amountAuto);
    el.classList.toggle('hidden', !on);
    if (on) el.innerHTML = '🧮 <b>자동 합산됨</b> (퇴직연금 + ISA)';
  }
  /** 총 자산과 두 항목 합계가 어긋날 때 — 무엇을 누르면 맞춰지는지 한 줄로 알린다 */
  function paintSumHint(day) {
    const el = $('#accSumHint');
    if (!el) return;
    const acc = (day && day.account) || {};
    const sum = bothFilled(day) ? amountNum(acc.pension) + amountNum(acc.isa) : null;
    const amt = amountNum(acc.amount);
    if (sum === null || (amt !== null && amt === sum)) { el.classList.add('hidden'); el.textContent = ''; return; }
    el.classList.remove('hidden');
    el.innerHTML = `퇴직연금 + ISA 합계 <b>${wonText(sum)}</b> · <b>합산</b>을 누르면 총 자산이 맞춰집니다`;
  }
  /** 계좌 카드에서 합산·금액 변경 뒤 화면을 다시 맞춘다 */
  async function refreshAccountFields(day) {
    if (!day) return;
    const setVal = (sel, v) => { const el = $(sel); if (el && document.activeElement !== el) el.value = v; };
    setVal('#accAmount', day.account.amount || '');
    setVal('#accPension', day.account.pension || '');
    setVal('#accIsa', day.account.isa || '');
    paintAccAuto(day);
    paintSumHint(day);
    await paintAccStrip(day);
    await renderAccDelta(day);
  }
  async function prevAccountRecord(date) {
    const all = await getAllDays();
    const rows = all.filter(d => d.date < date && accountTotal(d) !== null)
      .sort((a, b) => b.date.localeCompare(a.date));
    return rows[0] || null;
  }
  function marketWhen(idx) {
    const at = (idx && idx.at) || '';
    const m = at.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
    return m ? `${Number(m[2])}/${Number(m[3])} ${m[4]}:${m[5]}` : '';
  }
  function renderIndex(acc) {
    const host = $('#idxTable');
    const note = $('#idxNote');
    const idx = acc && acc.index;
    // v1.3.10 — 코스피는 위 ‘한 줄 3칸’ 첫 칸에 크게 나오므로, 여기 표에는 코스닥만 적는다
    if (!idx || !idx.kosdaq) {
      host.innerHTML = '<div class="idx-empty">코스닥 지수를 아직 불러오지 않았습니다. <b>지수 불러오기</b>를 누르거나 <b>직접 입력</b>으로 채워 주세요.</div>';
      note.textContent = hasBridge
        ? '네이버 금융 시세를 앱 안에서 바로 가져옵니다 · 휴장일에는 직전 거래일 마감 지수'
        : '브라우저 미리보기에서는 직접 입력으로 채웁니다';
      return;
    }
    host.innerHTML = [['kosdaq', '코스닥']].map(([k, label]) => {
      const it = idx[k];
      if (!it) return '';
      const diff = Number(it.diff) || 0;
      const pct = Number(it.pct) || 0;
      const cls = diff > 0 ? 'up' : (diff < 0 ? 'down' : 'flat');
      const mark = diff > 0 ? '▲ +' : (diff < 0 ? '▼ -' : '– ');
      const pctSign = pct > 0 ? '+' : (pct < 0 ? '-' : '');
      return `<div class="idx-row">
          <span class="idx-name">${label}</span>
          <span class="idx-val">${fmtNum(it.value, 2)}</span>
          <span class="idx-chg ${cls}">${mark}${fmtNum(Math.abs(diff), 2)} (${pctSign}${fmtNum(Math.abs(pct), 2)}%)</span>
        </div>`;
    }).join('');
    const when = marketWhen(idx);
    const src = idx.source === 'drive' ? '드라이브 패치' : (idx.source === 'manual' ? '직접 입력' : (idx.source === 'naver-daily' ? '네이버 일별시세' : '네이버 금융'));
    note.textContent = [when ? when + ' 기준' : '', src, idx.fetchedAt ? timeAgo(idx.fetchedAt) : '']
      .filter(Boolean).join(' · ');
  }
  /* ---------------- 한 줄 3칸 — 코스피 | 🏦 퇴직연금 | 💼 ISA (v1.3.10) ----------------
     사진처럼 대표 수치를 크게, 그 아래 전일 대비·수익률을 작게 한 줄에 나란히 둔다.
     좁은 폰 폭·큰 금액에서도 두 줄로 밀리지 않도록 글자 크기를 칸 폭에 맞춰 줄인다. */
  const ACC_STRIP_MAX = 24, ACC_STRIP_MIN = 9.5;
  const ACC_SUB_MAX = 11, ACC_SUB_MIN = 7;
  /** 한 줄짜리 글자가 칸 폭에 들어가는 가장 큰 글자 크기 */
  function fitSizeOf(el, maxPx, minPx) {
    const w = el.clientWidth;
    if (!w) return maxPx;
    let lo = minPx, hi = maxPx, best = minPx;
    while (hi - lo > 0.15) {
      const mid = (lo + hi) / 2;
      el.style.fontSize = mid + 'px';
      if (el.scrollWidth <= w) { best = mid; lo = mid; } else { hi = mid; }
    }
    return best;
  }
  /** 세 칸이 같은 글자 크기를 쓰도록 가장 좁게 맞는 크기를 한 번에 정한다 */
  function fitAccStrip() {
    const group = (sel, maxPx, minPx) => {
      const els = $$('#accStrip ' + sel);
      if (!els.length) return;
      let size = maxPx;
      els.forEach(el => { el.style.fontSize = maxPx + 'px'; });
      els.forEach(el => { size = Math.min(size, fitSizeOf(el, maxPx, minPx)); });
      size = Math.max(minPx, Math.floor(size * 10) / 10);
      // 칸 폭은 정수로 반올림되므로, 막 끝에 걸린 칸이 1px 넘칠 수 있다 — 넘치지 않을 때까지 조금씩 줄인다
      for (let guard = 0; guard < 40; guard++) {
        els.forEach(el => { el.style.fontSize = size + 'px'; });
        if (els.every(el => el.scrollWidth <= el.clientWidth)) break;
        if (size <= minPx) break;
        size = Math.max(minPx, +(size - 0.2).toFixed(1));
      }
    };
    group('.acc-v', ACC_STRIP_MAX, ACC_STRIP_MIN);
    group('.acc-s', ACC_SUB_MAX, ACC_SUB_MIN);
  }
  /** 전일 대비·수익률 문구 — 상승 빨강 · 하락 파랑 (값이 없으면 안내)
      opts.compact 면 큰 금액을 ‘781만’처럼 짧게 — 좁은 칸에서도 한 줄에 들어가게 */
  function accSubOf(cur, prev, emptyMsg, opts) {
    const compact = !!(opts && opts.compact);
    if (cur === null) return { cls: 'flat', text: emptyMsg || '금액을 적으면 표시' };
    if (prev === null || prev === undefined) return { cls: 'flat', text: '첫 기록' };
    const diff = cur - prev;
    if (!diff) return { cls: 'flat', text: '전일과 같음' };
    const pct = prev ? Math.abs(diff) / prev * 100 : null;
    const pctTxt = (pct !== null && isFinite(pct)) ? ` (${fmtNum(pct, 2)}%)` : '';
    const abs = Math.abs(diff);
    const amount = (compact || abs >= 1000000)
      ? compactWon(abs)
      : fmtThousands(String(Math.round(abs)));
    return { cls: diff > 0 ? 'up' : 'down', text: `${diff > 0 ? '▲ +' : '▼ -'}${amount}${pctTxt}` };
  }
  /** 칸의 수치·아래줄을 그린다 (value 가 null 이면 안내만 — 칸 높이도 줄어든다) */
  function paintStripCell(vSel, sSel, value, unit, sub) {
    const v = $(vSel), s = $(sSel);
    if (!v || !s) return;
    v.innerHTML = value === null ? '<span class="ph">—</span>' : `${fmtThousands(String(Math.round(value)))}${unit ? '<span class="u">원</span>' : ''}`;
    if (v.parentElement) v.parentElement.classList.toggle('empty', value === null);
    s.className = 'acc-s ' + sub.cls;
    s.textContent = sub.text;
  }
  async function paintAccStrip(day) {
    if (!day) return;
    const acc = day.account || {};
    const cur = accountTotal(day);
    const prev = cur === null ? null : await prevAccountRecord(day.date);
    // 1) 코스피 — 지수는 ‘지수’ 그대로, 등락률까지 (상승 빨강 · 하락 파랑)
    const kp = acc.index && acc.index.kospi;
    if (kp && Number(kp.value)) {
      const diff = Number(kp.diff) || 0, pct = Number(kp.pct) || 0;
      const v = $('#stripKospi'), s = $('#stripKospiS');
      v.textContent = fmtNum(kp.value, 2);
      if (v.parentElement) v.parentElement.classList.remove('empty');
      s.className = 'acc-s ' + (diff > 0 ? 'up' : (diff < 0 ? 'down' : 'flat'));
      s.textContent = `${diff > 0 ? '▲ +' : (diff < 0 ? '▼ -' : '')}${fmtNum(Math.abs(diff), 2)}` +
        ` (${pct > 0 ? '+' : (pct < 0 ? '-' : '')}${fmtNum(Math.abs(pct), 2)}%)`;
    } else {
      paintStripCell('#stripKospi', '#stripKospiS', null, false, { cls: 'flat', text: '지수 없음' });
    }
    // 2) 두 계좌 — 전날 기록의 같은 칸과 견줘 전일 대비·수익률
    const prevAcc = (prev && prev.account) || null;
    const pv = amountNum(acc.pension), iv = amountNum(acc.isa);
    const pp = prevAcc ? amountNum(prevAcc.pension) : null;
    const pi = prevAcc ? amountNum(prevAcc.isa) : null;
    // 한 칸만 ‘781만’처럼 줄이면 나란한 두 칸이 달라 보인다 — 둘 다 같은 방식으로
    const dp = (pv !== null && pp !== null) ? Math.abs(pv - pp) : 0;
    const di = (iv !== null && pi !== null) ? Math.abs(iv - pi) : 0;
    const compact = Math.max(dp, di) >= 1000000;
    paintStripCell('#stripPension', '#stripPensionS', pv, true,
      accSubOf(pv, pp, null, { compact }));
    paintStripCell('#stripIsa', '#stripIsaS', iv, true,
      accSubOf(iv, pi, null, { compact }));
    fitAccStrip();
  }
  async function renderAccDelta(day) {
    const el = $('#accDelta');
    const cur = accountTotal(day);
    if (cur === null) {
      el.className = 'acc-delta';
      el.innerHTML = '🏦 퇴직연금 · 💼 ISA 금액을 적으면 <b>전날 대비 증감</b>을 자동으로 계산해 드립니다.';
      return;
    }
    const prev = await prevAccountRecord(day.date);
    if (!prev) {
      el.className = 'acc-delta flat';
      el.innerHTML = `<div class="dl-row"><span class="dl">전날 대비</span> <b>첫 기록</b></div>` +
        `<div class="ds">퇴직연금 + ISA 합계 ${wonText(cur)}</div>`;
      return;
    }
    const before = accountTotal(prev);
    const diff = cur - before;
    const md = prev.date.slice(5).replace('-', '/');
    if (!diff) {
      el.className = 'acc-delta flat';
      el.innerHTML = `<div class="dl-row"><span class="dl">전날 대비</span> <b>변동 없음</b></div>` +
        `<div class="ds">${md} 기록 ${wonText(before)} 기준 · 오늘 합계 ${wonText(cur)}</div>`;
      return;
    }
    const up = diff > 0;
    el.className = 'acc-delta ' + (up ? 'up' : 'down');
    el.innerHTML = `<div class="dl-row"><span class="dl">전날 대비</span> <b>${up ? '▲ +' : '▼ -'}${wonText(diff)}</b></div>` +
      `<div class="ds">${md} 기록 ${wonText(before)} 기준 · 오늘 합계 ${wonText(cur)}</div>`;
  }
  async function renderAccount(day) {
    const card = $('#accountCard');
    const st = marketState(day.date, day);
    const acc = day.account || { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null };
    const hasData = !!(acc.amount || acc.note || acc.photos.length || acc.index || acc.pension || acc.isa);
    const mode = settings.accountMode || 'auto';

    let show = false, note = '';
    if (mode === 'off') show = false;
    else if (mode === 'always') { show = true; note = st.open ? '장 열리는 날' : `${st.reason} · 강제 표시`; }
    else {
      show = st.open || hasData;
      note = st.open ? '장 열리는 날' : `${st.reason} · 기록 있음`;
    }
    card.classList.toggle('hidden', !show);
    $('#accountCard').dataset.state = show ? (st.open ? 'open' : 'closed') : 'off';
    if (!show) return;

    $('#accountState').textContent = note;
    const setVal = (sel, v) => { const el = $(sel); if (document.activeElement !== el && el.value !== v) el.value = v; };
    setVal('#accAmount', acc.amount || '');
    setVal('#accPension', acc.pension || '');
    setVal('#accIsa', acc.isa || '');
    setVal('#accNote', acc.note || '');
    // 두 칸만 있고 총 자산이 비어 있으면 화면을 열 때 합산해 둔다
    if (bothFilled(day) && amountNum(acc.amount) === null && !acc.amountManual) {
      await applyAutoSum(day, { force: true });
      setVal('#accAmount', acc.amount || '');
    }
    paintAccAuto(day);
    paintSumHint(day);
    renderIndex(acc);
    await paintAccStrip(day);
    await renderAccDelta(day);
    $('#accHint').textContent = mode === 'always'
      ? '항상 표시 중 · 설정에서 “개장일만”으로 바꿀 수 있어요'
      : '평일 장 열리는 날에만 자동으로 보입니다 · 설정에서 끌 수 있어요';
    await renderAccPhotos(day);
    paintOcrState(day);
  }

  /* ---------------- ✍️ 손글씨·그림 (v1.5.7 · 애플 펜슬) -------------
     주간 종이의 날짜 칸과 MEMO 칸에 손으로 쓰고 그린다. 일간 화면의 같은 카드도 같은 그림이다.
       · 저장 모양(벡터): day.draw = { v:1, ar, strokes:[{ m, c, s, p:[x,y,압력,…] }], ts }
         x·y 는 칸 폭/높이 대비 0~1, 굵기 s 는 칸 폭의 % — 화면 배율·PDF 칸이 달라도 같은 자리·같은 비례로 찍힌다.
         (그림을 벡터로 두는 이유: 되돌리기·지우기가 정확하고, 확대·인쇄에서도 깨지지 않으며,
          투명 PNG 로 구우면 한 장에 수백 KB 라 동기화 JSON 이 무거워지기 때문)
       · 화면: 칸 위에 겹친 투명 <canvas> (PDF 장도 같은 canvas 라 그대로 인쇄된다)
       · 애플 펜슬: pointerType==='pen' 만 긋는다(팜 리젝션) — 아이패드에서는 기본값,
         폰·PC 에서는 [손가락·마우스도] 로 그린다. 압력(ev.pressure)이 있으면 굵기가 따라간다. */
  const PEN_COLORS = [
    { c: '#1F1B16', label: '검정' },
    { c: '#C0392B', label: '빨강' },
    { c: '#2F6FB0', label: '파랑' },
    { c: '#E8B21A', label: '노랑' },
    { c: '#3E8E5A', label: '초록' }
  ];
  const PEN_SIZES = [{ k: 0.55, label: '가늘게' }, { k: 1.0, label: '보통' }, { k: 1.9, label: '굵게' }];
  const PEN_HI_MUL = 3.4;                       // 형광펜은 같은 굵기 단계에서 3.4배 넓게
  const PEN_MAX_POINTS = 4000;                  // 한 획이 지나치게 길어지지 않게 (동기화 크기 보호)
  const drawMap = new Map();                    // 이번에 그린 종이의 그림 — canvas[data-dk] 가 찾아 쓴다

  function normalizeDraw(d) {
    if (!d || typeof d !== 'object' || !Array.isArray(d.strokes)) return null;
    const strokes = [];
    for (const s of d.strokes) {
      if (!s || !Array.isArray(s.p) || s.p.length < 6) continue;
      const p = [];
      for (const v of s.p) { const n = Number(v); if (Number.isFinite(n)) p.push(n); }
      if (p.length < 6 || p.length % 3) continue;
      strokes.push({
        m: (s.m === 'hi' || s.m === 'er') ? s.m : 'pen',
        c: (typeof s.c === 'string' && /^#[0-9a-fA-F]{6}$/.test(s.c)) ? s.c : '#1F1B16',
        s: Math.min(12, Math.max(0.2, Number(s.s) || 1)),
        p: p.slice(0, PEN_MAX_POINTS * 3)
      });
    }
    if (!strokes.length) return null;
    const ar = Number(d.ar);
    return { v: 1, ar: (ar > 0.1 && ar < 10) ? ar : 0.68, strokes, ts: Number(d.ts) || 0 };
  }
  function drawHasInk(draw) { return !!(draw && draw.strokes && draw.strokes.length); }
  /** 한 획을 그린다 — 압력이 있으면 구간마다 굵기를 다르게 */
  function paintStroke(ctx, st, w, h) {
    const pts = st.p;
    const n = Math.floor(pts.length / 3);
    if (!n) return;
    const base = Math.max(0.55, (st.s / 100) * w);
    const mul = st.m === 'hi' ? PEN_HI_MUL : (st.m === 'er' ? 2.5 : 1);
    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    if (st.m === 'er') {
      ctx.globalCompositeOperation = 'destination-out';
      ctx.globalAlpha = 1;
      ctx.strokeStyle = '#000';
    } else {
      ctx.globalCompositeOperation = 'source-over';
      ctx.globalAlpha = st.m === 'hi' ? 0.34 : 1;
      ctx.strokeStyle = st.c;
    }
    if (n === 1) {
      const pr = pts[2] > 0 ? pts[2] : 0.5;
      ctx.fillStyle = ctx.strokeStyle;
      ctx.beginPath();
      ctx.arc(pts[0] * w, pts[1] * h, base * mul * (0.55 + 0.9 * pr) * 0.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      return;
    }
    for (let i = 1; i < n; i++) {
      const a = (i - 1) * 3, b = i * 3;
      const p0 = pts[a + 2] > 0 ? pts[a + 2] : 0.5;
      const p1 = pts[b + 2] > 0 ? pts[b + 2] : 0.5;
      ctx.lineWidth = Math.max(0.5, base * mul * (0.55 + 0.9 * ((p0 + p1) / 2)));
      ctx.beginPath();
      ctx.moveTo(pts[a] * w, pts[a + 1] * h);
      ctx.lineTo(pts[b] * w, pts[b + 1] * h);
      ctx.stroke();
    }
    ctx.restore();
  }
  /** 그림 전체를 canvas 에 다시 그린다 (배경은 투명) */
  function renderDraw(ctx, draw, w, h) {
    ctx.clearRect(0, 0, w, h);
    if (!draw || !Array.isArray(draw.strokes)) return;
    for (const st of draw.strokes) paintStroke(ctx, st, w, h);
  }
  /** 인쇄용으로도 쓸 canvas 한 장 — 종이의 칸/PAD 안에 넣는다 */
  function drawCanvasHtml(prefix, dk) {
    return `<canvas class="draw-layer ${prefix}-draw" data-dk="${esc(dk)}" aria-hidden="true"></canvas>`;
  }
  /** 그림 canvas 를 지금 칸 크기에 맞춰 픽셀 크기를 잡는다 (화면 배율·확대가 달라도 선 굵기 비례 유지) */
  function sizeDrawCanvas(cv) {
    const box = cv.getBoundingClientRect();
    if (!box.width || !box.height) return false;      // 아직 화면에 앉지 않음 — 나중에 다시
    const scale = Math.min(3, Math.max(1.5, 760 / Math.max(box.width, box.height)));
    const w = Math.max(1, Math.round(box.width * scale));
    const h = Math.max(1, Math.round(box.height * scale));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    return true;
  }
  /** 화면에 놓인 canvas[data-dk] 들을 지금 칸 크기에 맞춰 그린다 */
  function paintDrawCanvases(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('canvas[data-dk]').forEach(cv => {
      if (!sizeDrawCanvas(cv)) return;
      renderDraw(cv.getContext('2d'), drawMap.get(cv.dataset.dk), cv.width, cv.height);
    });
  }

  /* ----- 손글씨 판 (전체 화면) ----- */
  const penPad = {
    on: false, kind: 'day', date: '', dk: '', ar: 0.68,
    strokes: [], cur: null, dirty: false, changed: false,
    tool: 'pen', color: PEN_COLORS[0].c, size: 1.0, pencilOnly: false,
    canvas: null, ctx: null, last: null, pointerId: null, scale: 2
  };
  function padKeyOf(kind, date) { return (kind === 'wm' ? 'm:' : 'd:') + date; }
  function padDateTitle(kind, date) {
    const d = parseYmd(date);
    const wd = WEEKDAYS[d.getDay()];
    return `${d.getMonth() + 1}.${pad(d.getDate())} (${wd}) ` + (kind === 'wm' ? '주간 메모' : '손글씨');
  }
  function isIpadLike() {
    try { return navigator.maxTouchPoints > 1 && /Macintosh|MacIntel|iPad|iPhone/.test(navigator.platform || ''); }
    catch (e) { return false; }
  }
  /** 그 날 기록에 그림을 넣거나(스토로크가 있으면) 지운다 */
  async function writeDraw(kind, date, draw) {
    const day = await getDay(date);
    if (kind === 'wm') {
      const wm = weekMemoOf(day);
      if (draw) wm.draw = draw; else delete wm.draw;
    } else {
      if (draw) day.draw = draw; else delete day.draw;
    }
    await putDay(day);
    if (state.weekDays && state.weekDays[date]) state.weekDays[date] = day;
    if (state.dayData && state.dayData.date === date) state.dayData = day;
    drawMap.set(padKeyOf(kind, date), draw);
    return day;
  }
  /** 그 날·그 칸의 지금 그림 */
  function drawOf(kind, date) {
    const day = (state.weekDays && state.weekDays[date]) || (state.dayData && state.dayData.date === date ? state.dayData : null);
    if (!day) return null;
    return kind === 'wm' ? normalizeDraw(day.weekMemo && day.weekMemo.draw) : normalizeDraw(day.draw);
  }
  async function openDrawPad(kind, date, sourceEl) {
    const day = await getDay(date);
    const draw = kind === 'wm' ? normalizeDraw(day.weekMemo && day.weekMemo.draw) : normalizeDraw(day.draw);
    penPad.on = true;
    penPad.kind = kind === 'wm' ? 'wm' : 'day';
    penPad.date = date;
    penPad.dk = padKeyOf(penPad.kind, date);
    penPad.strokes = draw ? draw.strokes.map(s => ({ m: s.m, c: s.c, s: s.s, p: s.p.slice() })) : [];
    penPad.cur = null; penPad.dirty = false; penPad.pointerId = null; penPad.last = null;
    penPad.changed = false;
    penPad.tool = 'pen';
    penPad.pencilOnly = isIpadLike();             // 아이패드·아이폰은 펜슬 우선, 그 밖은 손가락·마우스
    // 칸의 모양(가로:세로)을 그대로 쓴다 — 종이 칸과 같은 자리에 찍히게
    let ar = draw ? draw.ar : 0;
    if (!(ar > 0.1)) {
      const box = sourceEl && sourceEl.getBoundingClientRect ? sourceEl.getBoundingClientRect() : null;
      ar = (box && box.width && box.height) ? box.width / box.height : 0.68;
    }
    penPad.ar = Math.min(10, Math.max(0.1, ar));
    const sheet = $('#drawPad');
    sheet.classList.remove('hidden');
    document.body.classList.add('dp-open');
    $('#dpTitle').textContent = padDateTitle(penPad.kind, date);
    paintPadTools();
    buildPadBackdrop(sourceEl);
    layoutDrawPad();
    $('#dpHint').textContent = penPad.pencilOnly
      ? '애플 펜슬로 그립니다 · 손가락은 긋지 않습니다(아래에서 바꿀 수 있어요)'
      : '손가락·마우스로도 그립니다 · [되돌리기]는 이번에 그린 것부터 하나씩';
  }
  function buildPadBackdrop(sourceEl) {
    const bg = $('#dpBg');
    if (!bg) return;
    bg.innerHTML = '';
    if (!sourceEl || !sourceEl.cloneNode) return;
    const box = sourceEl.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const clone = sourceEl.cloneNode(true);
    clone.querySelectorAll('canvas, button, textarea, input, .wd-wm-zooms, .wd-ph-handle, .wd-wm-add').forEach(n => n.remove());
    clone.classList.add('dp-clone');
    clone.style.position = 'absolute';
    clone.style.left = '0'; clone.style.top = '0';
    clone.style.width = box.width + 'px';
    clone.style.height = box.height + 'px';
    clone.style.transformOrigin = 'top left';
    clone.style.pointerEvents = 'none';
    bg.appendChild(clone);
    bg.dataset.k = String(box.width / Math.max(1, box.height));
  }
  function layoutDrawPad() {
    const stage = $('#dpStage');
    const boxEl = $('#dpBox');
    const cv = $('#dpCanvas');
    if (!stage || !boxEl || !cv) return;
    const sw = Math.max(80, stage.clientWidth - 16);
    const sh = Math.max(80, stage.clientHeight - 16);
    let w = sw, h = w / penPad.ar;
    if (h > sh) { h = sh; w = h * penPad.ar; }
    w = Math.floor(w); h = Math.floor(h);
    boxEl.style.width = w + 'px';
    boxEl.style.height = h + 'px';
    penPad.scale = Math.min(3, Math.max(2, window.devicePixelRatio || 1));
    cv.width = Math.max(1, Math.round(w * penPad.scale));
    cv.height = Math.max(1, Math.round(h * penPad.scale));
    cv.style.width = w + 'px';
    cv.style.height = h + 'px';
    penPad.canvas = cv;
    penPad.ctx = cv.getContext('2d');
    // 배경(같은 칸의 글·줄)을 판 크기에 맞춰 늘린다
    const bg = $('#dpBg');
    const clone = bg && bg.firstElementChild;
    if (clone) {
      const cw = parseFloat(clone.style.width) || 1;
      const chh = parseFloat(clone.style.height) || 1;
      const k = Math.min(w / cw, h / chh);
      clone.style.transform = `scale(${k})`;
    }
    renderPad();
  }
  function renderPad() {
    if (!penPad.ctx || !penPad.canvas) return;
    renderDraw(penPad.ctx, { strokes: penPad.strokes }, penPad.canvas.width, penPad.canvas.height);
  }
  function closeDrawPad(opts) {
    penPad.on = false;
    penPad.changed = false;
    penPad.strokes = []; penPad.cur = null; penPad.last = null; penPad.pointerId = null;
    const sheet = $('#drawPad');
    if (sheet) sheet.classList.add('hidden');
    document.body.classList.remove('dp-open');
    const bg = $('#dpBg');
    if (bg) bg.innerHTML = '';
    if (opts && opts.repaint) refreshDrawViews();
  }
  /** 그림을 저장한 뒤 화면 다시 그리기 — 처음 그린 칸은 canvas 자체가 없어 다시 그려야 한다 */
  async function refreshDrawViews() {
    try {
      if (state.view === 'week' && state.weekMode === 'diary' && state.diaryPage === 'week') {
        await renderWeekDiary();
      } else if (state.view === 'week') {
        await renderWeek();
      } else if (state.view === 'day') {
        paintDayDraw(state.dayData);
      }
    } catch (e) { /* 화면 갱신 실패해도 기록은 이미 저장됨 */ }
  }
  async function saveDrawPad() {
    const draw = penPad.strokes.length
      ? { v: 1, ar: penPad.ar, strokes: penPad.strokes.map(s => ({ m: s.m, c: s.c, s: s.s, p: s.p.slice() })), ts: Date.now() }
      : null;
    const kind = penPad.kind, date = penPad.date;
    await writeDraw(kind, date, draw);
    closeDrawPad({ repaint: true });
    toast(draw ? '손글씨를 저장했습니다' : '손글씨를 지웠습니다', 2400);
  }  function paintPadTools() {
    $$('#dpTools .dp-tool').forEach(b => b.classList.toggle('on', b.dataset.tool === penPad.tool));
    $$('#dpColors .dp-color').forEach(b => b.classList.toggle('on', b.dataset.color === penPad.color));
    $$('#dpSizes .dp-size').forEach(b => b.classList.toggle('on', Number(b.dataset.size) === penPad.size));
    const penOnly = $('#dpPenOnly');
    if (penOnly) {
      penOnly.textContent = penPad.pencilOnly ? '✏️ 펜슬만' : '👆 손가락·마우스도';
      penOnly.setAttribute('aria-pressed', penPad.pencilOnly ? 'true' : 'false');
      penOnly.classList.toggle('solid', penPad.pencilOnly);
    }
    const colors = $('#dpColors');
    if (colors) colors.classList.toggle('hidden', penPad.tool === 'er');
  }
  /** canvas 위 포인터 → 획 */
  function padPoint(ev) {
    const cv = penPad.canvas;
    const box = cv.getBoundingClientRect();
    const x = (ev.clientX - box.left) / Math.max(1, box.width);
    const y = (ev.clientY - box.top) / Math.max(1, box.height);
    const pr = (typeof ev.pressure === 'number' && ev.pressure > 0) ? Math.min(1, ev.pressure) : 0.5;
    return { x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)), p: pr };
  }
  function padDown(ev) {
    if (!penPad.on) return;
    if (penPad.pencilOnly && ev.pointerType !== 'pen') return;      // 팜 리젝션 — 손가락은 긋지 않는다
    if (ev.pointerType === 'pen' && ev.button !== undefined && ev.button > 0) return;
    if (penPad.pointerId != null) return;
    ev.preventDefault();
    penPad.pointerId = ev.pointerId;
    try { penPad.canvas.setPointerCapture(ev.pointerId); } catch (e) { /* 무시 */ }
    const pt = padPoint(ev);
    const st = {
      m: penPad.tool === 'hi' ? 'hi' : (penPad.tool === 'er' ? 'er' : 'pen'),
      c: penPad.tool === 'er' ? '#000000' : penPad.color,
      s: penPad.size, p: [pt.x, pt.y, pt.p]
    };
    penPad.cur = st;
    penPad.strokes.push(st);
    penPad.dirty = true;
    penPad.changed = true;
    // 점 하나는 pointerup 에서 그린다
  }
  function padMove(ev) {
    if (!penPad.on || penPad.pointerId !== ev.pointerId || !penPad.cur) return;
    ev.preventDefault();
    const pt = padPoint(ev);
    const p = penPad.cur.p;
    const n = p.length;
    const lastX = p[n - 3], lastY = p[n - 2];
    const curW = penPad.canvas.width, curH = penPad.canvas.height;
    if (Math.abs(pt.x - lastX) * curW < 0.7 && Math.abs(pt.y - lastY) * curH < 0.7) return;   // 너무 촘촘하면 건너뛴다
    if (p.length >= PEN_MAX_POINTS * 3) { padUp(ev); return; }
    p.push(pt.x, pt.y, pt.p);
    // 방금 붙은 구간만 그린다 (전체를 다시 그리면 느리다)
    const tmp = { m: penPad.cur.m, c: penPad.cur.c, s: penPad.cur.s, p: [lastX, lastY, p[n - 1], pt.x, pt.y, pt.p] };
    paintStroke(penPad.ctx, tmp, curW, curH);
  }
  function padUp(ev) {
    if (!penPad.on || (ev && penPad.pointerId !== ev.pointerId)) return;
    if (penPad.cur && penPad.cur.p.length === 3) {
      // 점 하나 — 그 자리에 작은 점을 찍는다
      paintStroke(penPad.ctx, penPad.cur, penPad.canvas.width, penPad.canvas.height);
    }
    penPad.cur = null;
    penPad.pointerId = null;
    penPad.dirty = false;
    paintPadTools();
  }
  function undoPadStep() {
    if (!penPad.on) return;
    if (!penPad.strokes.length) { toast('되돌릴 손글씨가 없습니다', 2000); return; }
    penPad.strokes.pop();
    penPad.changed = true;
    renderPad();
  }
  function clearPad() {
    if (!penPad.on) return;
    if (!penPad.strokes.length) return;
    confirmDialog('손글씨 모두 지우기', '이 칸에 그린 손글씨를 모두 지웁니다. [저장]을 눌러야 기록에서도 지워집니다.').then(ok => {
      if (!ok) return;
      penPad.strokes = [];
      penPad.changed = true;
      renderPad();
    });
  }

  /* ---------------- ✍️ 주간 종이 위 직접 필기 (v1.5.8) ----------------
     판을 열지 않는다. 종이의 칸마다 깔린 투명 canvas 가 포인터를 받아 그 자리에서 긋는다.
       · 펜을 대기 시작한 칸을 그 획의 칸으로 정한다(칸 자동 매핑) — MEMO 칸은 그 주 일요일 기록
       · 저장 모양은 v1.5.7 그대로 day.draw / weekMemo.draw (좌표 0~1 · 굵기 폭 %)
       · 획이 끝날 때마다 그 칸만 저장한다(자동 저장) — 완료를 누르지 않아도 남는다 */
  const penInk = {
    pencilOnly: false,             // 아이패드·아이폰은 펜슬 우선 (openDrawPad 와 같은 규칙)
    tool: 'pen', color: PEN_COLORS[0].c, size: 1.0,
    cells: new Map(),              // dk -> { dk, kind, date, ar, strokes:[…] }
    order: [],                     // 그은 순서대로 획 — 되돌리기는 마지막 획부터
    cur: null, curCell: null, curCv: null, pointerId: null
  };
  if (isIpadLike()) penInk.pencilOnly = true;

  /** 지금 종이에서 필기할 수 있는 칸들 — 날짜 칸 7개 + MEMO 칸 */
  function inkCellsOfPage() {
    const page = $('#wdPage');
    if (!page) return [];
    const out = [];
    page.querySelectorAll('.wd-day').forEach(cell => {
      const body = cell.querySelector('.wd-dbody');
      if (body) out.push({ kind: 'day', date: cell.dataset.date, body });
    });
    const wm = page.querySelector('.wd-wm');
    if (wm && wm.dataset.week) {
      const body = wm.querySelector('.wd-wm-body');
      if (body) out.push({ kind: 'wm', date: wm.dataset.week, body });
    }
    return out;
  }
  /** 필기 모드 — 빈 칸에도 투명 canvas 를 깔고 포인터를 연결한다 (그림이 있는 칸은 지금 크기로 다시 앉힌다) */
  function prepareInkPage() {
    const page = $('#wdPage');
    if (!page) return;
    inkCellsOfPage().forEach(({ kind, date, body }) => {
      const dk = padKeyOf(kind, date);
      let cv = body.querySelector('canvas.draw-layer');
      if (!cv) {
        cv = document.createElement('canvas');
        cv.className = 'draw-layer wd-draw';
        cv.dataset.dk = dk;
        cv.setAttribute('aria-hidden', 'true');
        body.appendChild(cv);
      }
      cv.dataset.dk = dk;
      if (!sizeDrawCanvas(cv)) return;
      renderDraw(cv.getContext('2d'), drawMap.get(dk) || null, cv.width, cv.height);
      bindInkCanvas(cv);
    });
  }
  function bindInkCanvas(cv) {
    if (!cv || cv.dataset.inkBound === '1') return;
    cv.dataset.inkBound = '1';
    cv.addEventListener('pointerdown', inkDown);
    cv.addEventListener('pointermove', inkMove);
    cv.addEventListener('pointerup', inkUp);
    cv.addEventListener('pointercancel', inkUp);
    cv.addEventListener('lostpointercapture', inkUp);
    cv.addEventListener('contextmenu', ev => ev.preventDefault());
    // 필기 중 canvas 를 누른 것이 칸 단추(일간 보기)로 새어 나가지 않게
    cv.addEventListener('click', ev => {
      if (!state.penMode) return;
      ev.preventDefault();
      ev.stopPropagation();
    }, true);
  }
  /** 화면을 다시 그리면 예전 칸의 canvas 는 사라진다 — 획은 이미 저장됐으므로 세션만 비운다 */
  function penInkReset() {
    penInk.cells.clear();
    penInk.order.length = 0;
    penInk.cur = null; penInk.curCell = null; penInk.curCv = null; penInk.pointerId = null;
  }
  function inkMetaOf(dk) {
    const wm = String(dk).charAt(0) === 'm';
    return { dk: String(dk), kind: wm ? 'wm' : 'day', date: String(dk).slice(2) };
  }
  /** 그 칸의 지금 획들 — 처음 만질 때 기록(day.draw/weekMemo.draw)에서 이어받는다 (v1.5.7 호환) */
  function penInkCellFor(dk) {
    let cell = penInk.cells.get(dk);
    if (cell) return cell;
    const meta = inkMetaOf(dk);
    const draw = drawOf(meta.kind, meta.date) || drawMap.get(dk) || null;
    cell = {
      dk: meta.dk, kind: meta.kind, date: meta.date,
      ar: (draw && draw.ar) || 0,
      strokes: draw ? draw.strokes.map(s => ({ m: s.m, c: s.c, s: s.s, p: s.p.slice() })) : []
    };
    penInk.cells.set(dk, cell);
    return cell;
  }
  function inkCanvasOf(dk) {
    const page = $('#wdPage');
    if (!page) return null;
    return Array.from(page.querySelectorAll('canvas.draw-layer')).find(cv => cv.dataset.dk === dk) || null;
  }
  function markInkTarget(cv, on) {
    const body = cv && cv.parentElement;
    if (body) body.classList.toggle('ink-on', !!on);
  }
  function inkPoint(ev, cv) {
    const box = cv.getBoundingClientRect();
    const x = (ev.clientX - box.left) / Math.max(1, box.width);
    const y = (ev.clientY - box.top) / Math.max(1, box.height);
    const pr = (typeof ev.pressure === 'number' && ev.pressure > 0) ? Math.min(1, ev.pressure) : 0.5;
    return { x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)), p: pr };
  }
  function inkDown(ev) {
    if (!state.penMode) return;
    if (penInk.pencilOnly && ev.pointerType !== 'pen') return;      // 팜 리젝션 — 손가락은 종이를 민다
    if (ev.pointerType === 'pen' && ev.button !== undefined && ev.button > 0) return;
    if (penInk.pointerId != null) return;
    const cv = ev.currentTarget;
    if (!cv || !sizeDrawCanvas(cv)) return;
    ev.preventDefault();
    const pt = inkPoint(ev, cv);
    const cell = penInkCellFor(cv.dataset.dk);
    if (!(cell.ar > 0.1)) {
      const box = cv.getBoundingClientRect();
      cell.ar = Math.min(10, Math.max(0.1, box.width / Math.max(1, box.height)));
    }
    penInk.pointerId = ev.pointerId;
    try { cv.setPointerCapture(ev.pointerId); } catch (e) { /* 무시 */ }
    const st = {
      m: penInk.tool === 'hi' ? 'hi' : (penInk.tool === 'er' ? 'er' : 'pen'),
      c: penInk.tool === 'er' ? '#000000' : penInk.color,
      s: penInk.size, p: [pt.x, pt.y, pt.p], _tap: true
    };
    cell.strokes.push(st);
    penInk.order.push(st);
    penInk.cur = st; penInk.curCell = cell; penInk.curCv = cv;
    markInkTarget(cv, true);
  }
  function inkMove(ev) {
    if (!state.penMode || penInk.pointerId !== ev.pointerId || !penInk.cur) return;
    const cv = penInk.curCv;
    if (!cv) return;
    ev.preventDefault();
    const pt = inkPoint(ev, cv);
    const p = penInk.cur.p;
    const n = p.length;
    const lastX = p[n - 3], lastY = p[n - 2];
    if (Math.abs(pt.x - lastX) * cv.width < 0.7 && Math.abs(pt.y - lastY) * cv.height < 0.7) return;
    if (p.length >= PEN_MAX_POINTS * 3) { inkUp(ev); return; }
    p.push(pt.x, pt.y, pt.p);
    penInk.cur._tap = false;
    paintStroke(cv.getContext('2d'),
      { m: penInk.cur.m, c: penInk.cur.c, s: penInk.cur.s, p: [lastX, lastY, p[n - 1], pt.x, pt.y, pt.p] },
      cv.width, cv.height);
  }
  function inkUp(ev) {
    if (penInk.pointerId == null) return;
    if (ev && ev.pointerId !== undefined && penInk.pointerId !== ev.pointerId) return;
    const cv = penInk.curCv, cell = penInk.curCell, st = penInk.cur;
    penInk.cur = null; penInk.curCell = null; penInk.curCv = null; penInk.pointerId = null;
    if (cv) markInkTarget(cv, false);
    if (!cell || !st) return;
    if (st.p.length === 3) {
      if (ev && ev.pointerType !== 'pen') {
        // 손가락·마우스로 살짝 눌렀다 뗀 것 — 글을 쓰려던 게 아니므로 점을 남기지 않는다
        const i = cell.strokes.indexOf(st);
        if (i >= 0) cell.strokes.splice(i, 1);
        const j = penInk.order.indexOf(st);
        if (j >= 0) penInk.order.splice(j, 1);
      } else if (cv) {
        paintStroke(cv.getContext('2d'), st, cv.width, cv.height);
      }
    }
    commitInkCell(cell).catch(e => toast('필기를 저장하지 못했습니다: ' + e.message, 3200));
  }
  /** 그 칸의 획을 기록에 담는다 — 획이 하나도 안 남으면 그림을 지운다 */
  async function commitInkCell(cell) {
    const inked = cell.strokes.some(s => s.m !== 'er');
    const draw = (cell.strokes.length && inked)
      ? {
        v: 1, ar: cell.ar || 0.68,
        strokes: cell.strokes.map(s => ({ m: s.m, c: s.c, s: s.s, p: s.p.slice() })),
        ts: Date.now()
      }
      : null;
    await writeDraw(cell.kind, cell.date, draw);
  }
  /** 되돌리기 — 이번에 그은 마지막 획부터 하나씩 */
  async function undoInk() {
    if (!state.penMode) return;
    const st = penInk.order.pop();
    if (!st) { toast('되돌릴 필기가 없습니다', 2000); return; }
    let cell = null;
    for (const c of penInk.cells.values()) {
      const i = c.strokes.indexOf(st);
      if (i >= 0) { c.strokes.splice(i, 1); cell = c; break; }
    }
    if (!cell) return;
    const cv = inkCanvasOf(cell.dk);
    if (cv && sizeDrawCanvas(cv)) renderDraw(cv.getContext('2d'), { strokes: cell.strokes }, cv.width, cv.height);
    await commitInkCell(cell);
  }
  function toggleInkPencilOnly() {
    penInk.pencilOnly = !penInk.pencilOnly;
    paintPenMode();
    toast(penInk.pencilOnly
      ? '펜슬만 — 손가락으로는 종이를 밀거나 확대합니다 (손바닥이 긋지 않습니다)'
      : '손가락·마우스로도 그립니다', 3200);
  }
  /** 도구 막대의 켜짐 표시 */
  function paintPenBar() {
    $$('#wdPenBar .wdp-tool').forEach(b => b.classList.toggle('on', b.dataset.pentool === penInk.tool));
    $$('#wdPenBar .wdp-color').forEach(b => b.classList.toggle('on', b.dataset.pencolor === penInk.color));
    $$('#wdPenBar .wdp-size').forEach(b => b.classList.toggle('on', Math.abs(Number(b.dataset.pensize) - penInk.size) < 0.01));
    const colors = $('#wdpColors');
    if (colors) colors.classList.toggle('hidden', penInk.tool === 'er');
    const penBtn = $('#wdpPencil');
    if (penBtn) {
      penBtn.textContent = penInk.pencilOnly ? '✏️ 펜슬만' : '👆 손가락도';
      penBtn.setAttribute('aria-pressed', penInk.pencilOnly ? 'true' : 'false');
      penBtn.classList.toggle('solid', penInk.pencilOnly);
    }
    const hint = $('#wdpHint');
    if (hint) hint.textContent = penInk.pencilOnly ? '손가락은 스크롤·확대' : '손가락·마우스로도 그립니다';
  }

  /* ---------------- 종합주가지수 (날짜 엄격 대조) ----------------
     불러온 지수는 **보고 있는 그 날짜의 마감 지수일 때만** 넣는다.
     오늘·미래·휴장일이면 다른 날짜 지수를 대신 넣지 않고 안내만 남긴다. */
  function indexDateOf(at) {
    const m = String(at || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? `${m[1]}-${m[2]}-${m[3]}` : '';
  }
  /** 네이버 일별시세 응답([["20261120", 시가, 고가, 저가, 종가, ...]])을 날짜·종가로 풀어 낸다 */
  function parseSiseRows(text) {
    const out = [];
    const re = /["']?(\d{8})["']?\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/g;
    let m;
    while ((m = re.exec(String(text || '')))) {
      const d = m[1];
      out.push({ date: `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`, close: Number(m[5]) });
    }
    return out.sort((a, b) => a.date.localeCompare(b.date));
  }
  /** 실시간(마지막 체결) 응답에서 그 종목들의 기준 날짜를 찾는다 */
  function realtimeStampOf(payload) {
    const j = typeof payload === 'string' ? readJSON(payload) : payload;
    const list = (j && j.datas) || [];
    const withAt = list.find(d => d && d.localTradedAt);
    return withAt ? indexDateOf(withAt.localTradedAt) : '';
  }
  /** 실시간 응답 → 그 날짜의 지수. 기준 날짜가 다르면 null (다른 날 지수를 넣지 않는다) */
  function pickIndexForDate(dateKey, payload) {
    const j = typeof payload === 'string' ? readJSON(payload) : payload;
    const num = v => { const n = parseFloat(String(v == null ? '' : v).replace(/,/g, '')); return isFinite(n) ? n : 0; };
    const pick = code => {
      const d = ((j && j.datas) || []).find(x => x.itemCode === code);
      if (!d) return null;
      return {
        value: num(d.closePriceRaw || d.closePrice),
        diff: num(d.compareToPreviousClosePriceRaw || d.compareToPreviousClosePrice),
        pct: num(d.fluctuationsRatioRaw || d.fluctuationsRatio),
        status: (d.compareToPreviousPrice && d.compareToPreviousPrice.name) || '',
        at: d.localTradedAt || ''
      };
    };
    const kospi = pick('KOSPI');
    const kosdaq = pick('KOSDAQ');
    if (!kospi && !kosdaq) return null;
    const stamp = indexDateOf((kospi && kospi.at) || (kosdaq && kosdaq.at));
    if (!stamp || stamp !== dateKey) return null;
    return { kospi, kosdaq, at: (kospi && kospi.at) || (kosdaq && kosdaq.at) || '' };
  }
  /** 실시간 응답을 그 날짜 칸에 넣는다 — 기준 날짜가 다르면 안내만 */
  async function applyRealtimeIndex(day, payload) {
    const dateKey = day.date;
    const note = $('#idxNote');
    const idx = pickIndexForDate(dateKey, payload);
    if (!idx) {
      const stamp = realtimeStampOf(payload);
      const reason = stamp ? `시세는 ${stamp} 기준입니다` : '해당 날짜 시세가 없습니다';
      if (note) note.textContent = `${dateKey} 기준 마감 지수가 아직 없습니다 · ${reason}. 다른 날짜 지수를 대신 넣지 않았습니다.`;
      toast(`${dateKey} 기준 마감 지수가 아직 없습니다`, 3600);
      return { ok: false, dateKey, stamp };
    }
    const acc = day.account;
    const old = acc.index || {};
    acc.index = {
      kospi: idx.kospi || old.kospi || null,
      kosdaq: idx.kosdaq || old.kosdaq || null,
      at: idx.at,
      source: 'naver',
      fetchedAt: Date.now()
    };
    await putDay(day);
    if (state.dayData === day) {
      renderIndex(acc);
      await paintAccStrip(day);
      if (note) note.textContent = `${dateKey} 마감 지수를 넣었습니다`;
    }
    return { ok: true, dateKey, at: idx.at };
  }
  /** 그 날짜 하루치 종가를 네이버 일별시세에서 찾는다(전일 종가로 등락도 계산) */
  async function fetchDailyIndex(dateKey) {
    const end = dateKey.replace(/-/g, '');
    const start = ymd(addDays(parseYmd(dateKey), -10)).replace(/-/g, '');
    const out = {};
    for (const [code, key] of [['KOSPI', 'kospi'], ['KOSDAQ', 'kosdaq']]) {
      try {
        const url = `https://api.finance.naver.com/siseJson.naver?symbol=${code}&requestType=1&startTime=${start}&endTime=${end}&timeframe=day`;
        const res = await netRequest('', 'GET', url, { Accept: 'text/plain' });
        if (res.status !== 200) continue;
        const rows = parseSiseRows(res.body);
        const i = rows.findIndex(r => r.date === dateKey);
        if (i < 0) continue;
        const row = rows[i];
        const prev = i > 0 ? rows[i - 1] : null;
        const diff = prev ? row.close - prev.close : 0;
        out[key] = {
          value: row.close, diff,
          pct: prev && prev.close ? (diff / prev.close) * 100 : 0,
          at: `${dateKey}T15:30:00+09:00`
        };
      } catch (e) { /* 한 종목 실패해도 다른 종목은 계속 */ }
    }
    return out;
  }
  async function fetchIndexes() {
    const day = dayForEdit();
    if (!day) return;
    const dateKey = day.date;
    const note = $('#idxNote');
    const btn = $('#idxFetch');
    btn.disabled = true;
    note.textContent = `${dateKey} 시세를 확인하는 중…`;
    try {
      let done = null;
      // 1) 오늘·미래 날짜만 실시간 시세를 본다(기준 날짜가 그 날짜와 같을 때만 입력)
      if (dateKey >= todayStr()) {
        const res = await netRequest('', 'GET', 'https://polling.finance.naver.com/api/realtime/domestic/index/KOSPI,KOSDAQ', {
          Accept: 'application/json',
          'User-Agent': 'Mozilla/5.0 (Linux; Android 14) NurungjiDiary/1.1.3'
        });
        if (res.status === 200) done = await applyRealtimeIndex(day, res.body);
        else note.textContent = `지수를 불러오지 못했습니다(HTTP ${res.status}) · [직접 입력]으로도 채울 수 있습니다.`;
      }
      // 2) 과거 날짜(또는 실시간이 그 날짜가 아닐 때) → 그 날짜 하루치 종가
      if (!done || !done.ok) {
        const daily = dateKey < todayStr() ? await fetchDailyIndex(dateKey) : null;
        if (daily && (daily.kospi || daily.kosdaq)) {
          const acc = day.account;
          acc.index = {
            kospi: daily.kospi || null,
            kosdaq: daily.kosdaq || null,
            at: `${dateKey}T15:30:00+09:00`,
            source: 'naver-daily',
            fetchedAt: Date.now()
          };
          await putDay(day);
          if (state.dayData === day) {
            renderIndex(acc);
            await paintAccStrip(day);
            note.textContent = `${dateKey} 마감 지수를 넣었습니다 · 휴장일은 직전 거래일이 아니라 그 날짜만 봅니다`;
          }
          done = { ok: true, dateKey };
        } else if (!done) {
          note.textContent = `${dateKey} 기준 마감 지수가 아직 없습니다 · 휴장일이거나 장 마감 전입니다. 다른 날짜 지수를 대신 넣지 않았습니다. [직접 입력]으로 채울 수 있습니다.`;
          toast(`${dateKey} 기준 마감 지수가 없습니다`, 3200);
        }
      }
      if (done && done.ok) toast(`${dateKey} 마감 지수를 넣었습니다`, 2600);
    } catch (e) {
      note.textContent = '지수를 불러오지 못했습니다(' + e.message + ') · [직접 입력]으로도 채울 수 있습니다.';
    } finally { btn.disabled = false; }
  }
  function openIndexEditor() {
    const idx = (state.dayData && state.dayData.account && state.dayData.account.index) || {};
    const diffText = it => {
      const d = Number(it && it.diff) || 0;
      return it && it.value ? (d > 0 ? '+' : (d < 0 ? '-' : '')) + fmtNum(Math.abs(d), 2) : '';
    };
    $('#idxKospiVal').value = idx.kospi ? fmtNum(idx.kospi.value, 2) : '';
    $('#idxKospiDiff').value = diffText(idx.kospi);
    $('#idxKosdaqVal').value = idx.kosdaq ? fmtNum(idx.kosdaq.value, 2) : '';
    $('#idxKosdaqDiff').value = diffText(idx.kosdaq);
    $('#idxEdit').classList.remove('hidden');
    $('#idxKospiVal').focus();
  }
  async function saveManualIndex() {
    const day = dayForEdit();
    if (!day) return;
    const num = sel => {
      const raw = String($(sel).value).replace(/[^\d.\-]/g, '');
      if (!raw) return null;
      const n = parseFloat(raw);
      return isFinite(n) ? n : null;
    };
    const build = (vSel, dSel) => {
      const v = num(vSel), d = num(dSel);
      if (v === null && d === null) return null;
      const value = v || 0, diff = d || 0;
      const base = value - diff;
      return { value, diff, pct: base ? (diff / base) * 100 : 0 };
    };
    const kospi = build('#idxKospiVal', '#idxKospiDiff');
    const kosdaq = build('#idxKosdaqVal', '#idxKosdaqDiff');
    if (!kospi && !kosdaq) { toast('코스피나 코스닥 지수를 적어 주세요'); return; }
    day.account.index = { kospi, kosdaq, at: '', source: 'manual', fetchedAt: Date.now() };
    await putDay(day);
    $('#idxEdit').classList.add('hidden');
    renderIndex(day.account);
    await paintAccStrip(day);
    toast('지수를 저장했습니다');
  }

  /* 구글 드라이브의 일자별 지수·계좌 패치 가져오기 */
  async function pullAccountPatch() {
    const key = driveKey();
    if (!key) { openSettings(); toast('구글 계정을 먼저 연결해 주세요', 3200); return; }
    if (!(await ensureGoogle(key, SCOPE_DRIVE, '구글 드라이브'))) return;
    busy(true, '드라이브에서 계좌 패치를 찾는 중…');
    try {
      const q = encodeURIComponent(`name = '${PATCH_NAME}' and trashed = false`);
      const listUrl = `https://www.googleapis.com/drive/v3/files?q=${q}&fields=files(id,name,modifiedTime,size)&pageSize=5&orderBy=modifiedTime desc`;
      const lr = await netRequest(key, 'GET', listUrl, {});
      if (lr.status !== 200) throw new Error('목록 조회 HTTP ' + lr.status);
      const files = (readJSON(lr.body) || {}).files || [];
      if (!files.length) {
        busy(false);
        const make = await confirmDialog('드라이브에 패치 파일이 없습니다',
          `‘${PATCH_NAME}’ 빈 틀을 드라이브에 만들어 둘까요?\n` +
          '한 번 만들어 두면 이후 피클(백엔드)이 같은 파일을 채워 넣을 때 앱에서 바로 읽을 수 있습니다.');
        if (!make) { toast('패치 파일을 찾지 못했습니다'); return; }
        busy(true, '빈 패치 파일을 만드는 중…');
        await createPatchTemplate(key);
        toast('드라이브에 빈 패치 파일을 만들었습니다', 4000);
        return;
      }
      busy(true, '패치를 내려받는 중…');
      const res = await netDownloadText(key, `https://www.googleapis.com/drive/v3/files/${files[0].id}?alt=media`, {});
      if (res.status !== 200) throw new Error('다운로드 HTTP ' + res.status);
      const patch = readJSON(res.body);
      if (!patch || !Array.isArray(patch.days)) throw new Error('패치 파일 형식이 아닙니다');
      const r = await applyAccountPatch(patch);
      toast(r.days ? `지수·계좌 ${r.days}일치를 반영했습니다` : '반영할 새 내용이 없습니다', 4000);
      if (r.days) {
        state.dayData = await getDay(state.day);
        await renderDay();
        await refreshCurrentView();
      }
    } catch (e) {
      toast('패치 실패: ' + e.message, 4500);
    } finally { busy(false); }
  }
  /* drive.file 스코프 대응: 앱이 직접 만든 파일만 보이므로 빈 틀을 한 번 만들어 둔다 */
  async function createPatchTemplate(clientId) {
    const boundary = 'nurungji' + Date.now().toString(36);
    const json = JSON.stringify({ app: 'nurungji-diary-account-patch', version: 1, days: [] });
    const bodyText = multipart(boundary, { name: PATCH_NAME, mimeType: 'application/json' }, json, 'application/json');
    const url = 'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,modifiedTime';
    const res = await netUpload(clientId, url, { 'Content-Type': 'multipart/related; boundary=' + boundary }, bodyText);
    if (res.status !== 200 && res.status !== 201) throw new Error('업로드 HTTP ' + res.status);
  }
  async function applyAccountPatch(patch) {
    let days = 0;
    for (let row of patch.days) {
      if (!row || !/^\d{4}-\d{2}-\d{2}$/.test(row.date || '')) continue;
      const day = await getDay(row.date);
      let touched = false;
      if (row.index && typeof row.index === 'object') {
        // 패치에 찍힌 기준 날짜가 그 항목의 날짜와 다르면 지수는 건너뛴다(다른 날 지수를 섞지 않는다)
        const patchDate = indexDateOf(row.index.at);
        if (patchDate && patchDate !== row.date) row = Object.assign({}, row, { index: null });
      }
      if (row.index && typeof row.index === 'object') {
        const idx = Object.assign({}, day.account.index || {});
        let idxTouched = false;
        for (const k of ['kospi', 'kosdaq']) {
          const src = row.index[k];
          if (!src || typeof src !== 'object') continue;
          idx[k] = {
            value: Number(src.value) || 0,
            diff: Number(src.diff) || 0,
            pct: Number(src.pct) || 0,
            at: src.at || (idx[k] && idx[k].at) || ''
          };
          idxTouched = true;
        }
        if (idxTouched) {
          idx.source = 'drive';
          idx.at = row.index.at || idx.at || '';
          idx.fetchedAt = Date.now();
          day.account.index = idx;
          touched = true;
        }
      }
      if (row.account && typeof row.account === 'object') {
        for (const k of ['amount', 'pension', 'isa', 'note']) {
          if (typeof row.account[k] === 'string' && row.account[k]) { day.account[k] = row.account[k]; touched = true; }
        }
      }
      if (touched) { await putDay(day); days++; }
    }
    return { days };
  }
  async function renderAccPhotos(day) {
    const host = $('#accPhotoGrid');
    const list = (day.account && day.account.photos) || [];
    host.innerHTML = '';
    for (const p of list) {
      const u = await photoUrl(p.id, true);
      const el = document.createElement('div');
      el.className = 'photo-thumb';
      el.setAttribute('role', 'button');
      el.tabIndex = 0;
      el.innerHTML = u ? `<img src="${u}" data-pid="${esc(p.id)}" alt="">` : '';
      if (p.aim && AIM_LABEL[p.aim]) el.insertAdjacentHTML('beforeend', `<span class="thumb-tag">${AIM_LABEL[p.aim]}</span>`);
      el.appendChild(makeThumbMove(() => openMovePhotoModal(p.id, day.date, 'account')));
      el.appendChild(makeThumbDelete(() => deleteAccPhoto(p.id)));
      el.addEventListener('click', () => openLightbox(list, list.findIndex(x => x.id === p.id), 'account'));
      el.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openLightbox(list, list.findIndex(x => x.id === p.id), 'account'); }
      });
      host.appendChild(el);
    }
    if (!list.length) {
      const d = document.createElement('div');
      d.className = 'photo-empty';
      d.textContent = '계좌 캡처 없음 · ‘＋ 계좌 캡처 첨부’로 추가하세요 (' + photoSaveShortText() + ')';
      host.appendChild(d);
    }
  }

  /* ---------------- 계좌 캡처 한국어 OCR (앱 전용) ---------------- */
  /** 네이티브 ML Kit 브리지가 있는지 (브라우저 미리보기에는 없음) */
  const OCR_READY = !!(Bridge && Bridge.ocrBegin);
  /* v1.7.8 — 미리보기 점검용 OCR 대체(테스트에서만). 실제 앱은 늘 네이티브 ocrCall 을 쓴다. */
  let ocrCallOverride = null;
  function ocrAvailable() { return OCR_READY || !!ocrCallOverride; }
  function runOcr(blob) {
    if (ocrCallOverride) return Promise.resolve().then(() => ocrCallOverride(blob));
    return ocrCall(blob);
  }
  /** 새로 고른 캡처 파일 — 저장본을 줄이기 전에 '원본 파일'에서 바로 글자를 읽는다 (v1.7.8) */
  async function ocrOriginalFile(file) {
    if (!ocrAvailable()) return null;
    try { return await runOcr(file); }
    catch (e) { return { ok: false, error: (e && e.message) || String(e) }; }
  }

  /** 사진 Blob 을 청크로 넘겨 네이티브 ML Kit 한국어 OCR 로 글자·금액을 읽는다. */
  function ocrCall(blob) {
    return new Promise((resolve, reject) => {
      if (!OCR_READY) { reject(new Error('이 기기에서는 자동 인식을 쓸 수 없습니다')); return; }
      const id = 'o' + (++netSeq);
      pending.set(id, { resolve, reject });
      (async () => {
        if (!Bridge.ocrBegin(id)) throw new Error('OCR 을 준비할 수 없습니다');
        const CH = 96000;
        for (let off = 0; off < blob.size; off += CH) {
          const buf = await blob.slice(off, off + CH).arrayBuffer();
          if (!Bridge.ocrChunk(id, bytesToB64(new Uint8Array(buf)))) throw new Error('이미지를 넘기지 못했습니다');
        }
        Bridge.ocrEnd(id);
      })().catch(e => {
        pending.delete(id);
        try { Bridge.ocrCancel(id); } catch (err) { /* 무시 */ }
        reject(e);
      });
      setTimeout(() => {
        if (pending.has(id)) { pending.delete(id); reject(new Error('글자 읽기 시간 초과')); }
      }, 90000);
    });
  }

  /** 저장된 사진 한 장을 읽어 금액 후보를 돌려준다. (다시 읽기 · 예전 캡처) */
  async function ocrPhoto(meta) {
    const rec = await getPhoto(meta.id);
    if (!rec || !rec.blob) return null;
    return await runOcr(rec.blob);
  }

  /**
   * 인식 결과를 계좌 칸에 채운다. 사용자가 이미 적은 칸은 절대 덮어쓰지 않는다.
   * 금액이 들어가면 ‘전날 대비’도 바로 다시 계산한다.
   */
  const AIM_LABEL = { pension: '퇴직연금', isa: 'ISA', total: '총액' };
  /** 캡처에서 대표 금액 하나 — 후보 중 가장 큰 금액(보통 잔액), 없으면 점수 1등 */
  /**
   * 캡처 대표 금액 — v1.3.6: 앱이 글자 크기·부호·퍼센트까지 보고 고른 `total` 을 먼저 쓴다.
   * (예전에는 후보 중 값이 가장 큰 숫자를 썼다. 그래서 총액이 잘못 읽히면 아래 수익금 줄이 대표가 됐다.)
   */
  function pickMainAmount(res) {
    if (!res) return null;
    if (res.total && res.total.value) return res.total;
    const list = ((res.candidates || []).filter(h => h && h.value)) || [];
    if (list.length) {
      const good = list.filter(h => !h.flagged && (h.score === undefined || h.score >= 0));
      const max = (good.length ? good : list).reduce((a, b) => (b.value > a.value ? b : a), (good.length ? good : list)[0]);
      return max.value >= 10000 ? max : (good[0] || list[0]);
    }
    return res.pension || res.isa || null;
  }
  function amountText(hit, withWon) {
    return withWon ? fmtNum(hit.value) + '원' : fmtThousands(String(hit.value));
  }

  /**
   * 인식 결과를 계좌 칸에 채운다.
   *  - opts.aim 이 있으면(퇴직연금·ISA 전용 캡처) 그 칸에 대표 금액을 그대로 넣는다.
   *  - 일반 첨부는 라벨이 명확한 항목만 채우고, 어느 항목인지 모를 금액은
   *    총액으로 밀어 넣지 않고 사용자가 고를 수 있게 남긴다(acc.ocr.pending).
   */
  async function applyOcrResult(day, res, opts) {
    opts = opts || {};
    if (!day || !res || !res.ok) return { filled: [], error: (res && res.error) || '금액을 읽지 못했습니다' };
    const acc = day.account;
    const filled = [];
    let totalFromLabel = false;      // 이번 캡처에 ‘총 평가금액’이 글자로 적혀 있었는지
    const put = (key, label, hit, withWon, force) => {
      if (!hit || !hit.value) return false;
      if (acc[key] && !force) return false;
      const text = amountText(hit, withWon);
      acc[key] = text;
      filled.push(label + ' ' + text);
      return true;
    };
    const base = {
      at: Date.now(),
      total: res.total ? { value: res.total.value, label: res.total.label || '' } : null,
      pension: res.pension ? { value: res.pension.value, label: res.pension.label || '' } : null,
      isa: res.isa ? { value: res.isa.value, label: res.isa.label || '' } : null,
      filled: [],
      pending: null
    };

    if (opts.aim) {
      // 전용 📷 버튼으로 올린 캡처 — 읽은 대표 금액을 그 항목에 바로 넣는다(이미 적힌 값도 바꾼다)
      const main = pickMainAmount(res);
      if (main) {
        const key = opts.aim === 'total' ? 'amount' : opts.aim;
        put(key, AIM_LABEL[opts.aim], main, opts.aim === 'total', true);
        if (opts.aim === 'total') { acc.amountAuto = false; acc.amountManual = true; }   // 캡처에 적힌 총액을 그대로 둔다
      }
    } else {
      const hasPension = !!(res.pension && res.pension.value);
      const hasIsa = !!(res.isa && res.isa.value);
      const hasTotalLabel = !!(res.total && res.total.value && res.total.label);
      if (hasPension) put('pension', '퇴직연금', res.pension, false);
      if (hasIsa) put('isa', 'ISA', res.isa, false);
      // ‘총 평가금액’처럼 항목이 글자로 확인된 경우에만 총액 칸을 채운다
      if (hasTotalLabel && put('amount', '총 평가금액', res.total, true)) {
        // 명세서에 적힌 총액은 그대로 둔다(퇴직연금 + ISA 로 덮어쓰지 않음)
        totalFromLabel = true;
        acc.amountAuto = false;
        acc.amountManual = true;
      }
      if (!hasPension && !hasIsa && !hasTotalLabel) {
        const main = pickMainAmount(res);
        if (main) base.pending = { value: main.value, raw: main.raw || fmtNum(main.value) + '원' };
      }
    }

    base.filled = filled.slice();
    if (filled.length || base.pending || !acc.ocr) acc.ocr = base;
    // 퇴직연금·ISA 두 칸이 차면 총 자산에 바로 합산 (명세서에 총액이 적혀 있으면 그 값을 그대로 둔다)
    await applyAutoSum(day, { force: !totalFromLabel });
    await putDay(day);
    const onScreen = !!(state.dayData && state.dayData.date === day.date && state.view === 'day');
    if (onScreen) {
      const setVal = (sel, v) => { const el = $(sel); if (el && document.activeElement !== el) el.value = v; };
      setVal('#accAmount', acc.amount || '');
      setVal('#accPension', acc.pension || '');
      setVal('#accIsa', acc.isa || '');
      paintAccAuto(day);
      await renderAccDelta(day);
      paintOcrState(day);
    }
    return { filled, pending: base.pending };
  }

  /** 새로 붙인 캡처들을 차례로 읽어 칸을 채운다. 캡처별 목표(aim)가 있으면 그 칸에 넣는다.
      preOcr: 방금 원본 파일에서 미리 읽어 둔 결과 { [photoId]: result } (v1.7.8 — 원본 OCR) */
  async function readAmountsFromCaptures(list, dayArg, preOcr) {
    const target = dayArg || dayForEdit();
    if (!ocrAvailable() || !target) return false;
    let filledAll = [];
    let pendingAny = null;
    busy(true, '캡처에서 금액을 읽는 중…');
    try {
      for (const meta of list) {
        try {
          const hasPre = !!(preOcr && meta && Object.prototype.hasOwnProperty.call(preOcr, meta.id));
          const res = hasPre ? preOcr[meta.id] : await ocrPhoto(meta);
          if (res && res.ok) {
            const r = await applyOcrResult(target, res, meta && meta.aim ? { aim: meta.aim } : null);
            filledAll = filledAll.concat(r.filled || []);
            if (r.pending) pendingAny = r.pending;
          }
        } catch (e) { /* 한 장 실패해도 나머지는 계속 */ }
      }
    } finally { busy(false); }
    if (filledAll.length) toast('금액을 채웠습니다 · ' + filledAll.join(', '), 4200);
    else if (pendingAny) toast(`인식된 금액 ${fmtNum(pendingAny.value)}원 · 어느 칸에 넣을지 골라 주세요`, 4600);
    else if (state.dayData === target) paintOcrState(target);
    return filledAll.length > 0;
  }

  /** ‘인식된 금액’을 사용자가 고른 칸에 넣는다(전날 대비도 다시 계산). */
  async function assignPendingOcr(aim) {
    const day = dayForEdit();
    if (!day) return;
    const acc = day.account;
    const pending = acc.ocr && acc.ocr.pending;
    if (!pending || !pending.value) return;
    const key = aim === 'pension' ? 'pension' : (aim === 'isa' ? 'isa' : 'amount');
    const text = aim === 'total' ? fmtNum(pending.value) + '원' : fmtThousands(String(pending.value));
    acc[key] = text;
    acc.ocr.pending = null;
    acc.ocr.filled = (acc.ocr.filled || []).concat([AIM_LABEL[aim] + ' ' + text]);
    await applyAutoSum(day, { force: true });      // 두 칸이 채워지면 총 자산에 바로 합산
    await putDay(day);
    const setVal = (sel, v) => { const el = $(sel); if (el) el.value = v; };
    setVal('#accAmount', acc.amount || '');
    setVal('#accPension', acc.pension || '');
    setVal('#accIsa', acc.isa || '');
    paintAccAuto(day);
    await renderAccDelta(day);
    paintOcrState(day);
    toast(`${AIM_LABEL[aim]} 칸에 ${text} 을 넣었습니다`, 3400);
  }

  /** 계좌 카드의 ‘캡처에서 금액 읽기’ 줄과, 항목을 못 정한 금액의 선택 버튼을 그린다. */
  function paintOcrState(day) {
    const el = $('#accOcrState');
    if (!el) return;
    const pick = $('#accOcrPick');
    if (pick) { pick.innerHTML = ''; pick.classList.add('hidden'); }
    el.classList.remove('ok');
    const ocr = day && day.account && day.account.ocr;
    if (!ocr) {
      el.textContent = ocrAvailable()
        ? '계좌 캡처를 올리면 앱이 글자를 읽어 빈 칸을 채워 줍니다. 퇴직연금·ISA 칸의 📷 로 올리면 그 칸에 바로 들어갑니다.'
        : '금액 자동 인식은 앱(APK)에서 동작합니다. 지금은 직접 입력해 주세요.';
      return;
    }
    const bits = [];
    if (ocr.total && ocr.total.value) bits.push('총액 ' + fmtNum(ocr.total.value) + '원');
    if (ocr.pension && ocr.pension.value) bits.push('퇴직연금 ' + fmtNum(ocr.pension.value) + '원');
    if (ocr.isa && ocr.isa.value) bits.push('ISA ' + fmtNum(ocr.isa.value) + '원');
    const pending = ocr.pending && ocr.pending.value ? ocr.pending : null;
    if (bits.length) {
      el.classList.add('ok');
      const kept = (ocr.filled && ocr.filled.length) ? '' : ' · 칸에 이미 값이 있어 그대로 둠';
      el.innerHTML = '🔍 캡처에서 읽은 금액 · <b>' + bits.join(' · ') + '</b>' + kept + ' · ' + timeAgo(ocr.at);
    } else if (pending) {
      el.innerHTML = `🔍 캡처에서 읽은 금액 <b>${fmtNum(pending.value)}원</b>` +
        (pending.raw && fmtNum(pending.value) + '원' !== pending.raw ? ` <span class="ocr-raw">(${esc(pending.raw)})</span>` : '') +
        ' · 항목을 못 알아봤습니다. 어느 칸에 넣을까요?';
    } else {
      el.textContent = '캡처에서 금액을 찾지 못했습니다. 직접 입력해 주세요.';
      return;
    }
    if (pending && pick) {
      pick.classList.remove('hidden');
      pick.innerHTML = `<div class="ocr-pick-btns">
          <button class="mini-btn solid" data-ocr-aim="pension">퇴직연금에 넣기</button>
          <button class="mini-btn solid" data-ocr-aim="isa">ISA에 넣기</button>
          <button class="mini-btn" data-ocr-aim="total">총액에 넣기</button>
          <button class="mini-btn ghost" data-ocr-skip="1">그냥 두기</button>
        </div>`;
      $$('[data-ocr-aim]', pick).forEach(b => b.addEventListener('click', () => assignPendingOcr(b.dataset.ocrAim)));
      const skip = $('[data-ocr-skip]', pick);
      if (skip) skip.addEventListener('click', async () => {
        const cur = dayForEdit();
        if (!cur || !cur.account.ocr) return;
        cur.account.ocr.pending = null;
        await putDay(cur);
        paintOcrState(cur);
      });
    }
  }

  function timeAgo(ts) {
    const s = Math.floor((Date.now() - ts) / 1000);
    if (s < 10) return '방금';
    if (s < 60) return s + '초 전';
    const m = Math.floor(s / 60);
    if (m < 60) return m + '분 전';
    return Math.floor(m / 60) + '시간 전';
  }
  /* 하루 1회 복용 체크 + 체크한 시각(HH:MM) 기록 */
  function nowHM() {
    const d = new Date();
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  /* '859' · '8:59' · '08:59' → '08:59', 범위를 벗어나면 null */
  function normalizeHM(v) {
    const d = String(v == null ? '' : v).replace(/[^\d]/g, '');
    if (!d) return '';
    let h, mm;
    if (d.length <= 2) { h = Number(d); mm = 0; }
    else { h = Number(d.slice(0, d.length - 2)); mm = Number(d.slice(-2)); }
    if (h > 23 || mm > 59) return null;
    return String(h).padStart(2, '0') + ':' + String(mm).padStart(2, '0');
  }
  function medTakenLabel(meds) {
    if (!meds || !meds.done) return '';
    return meds.time || '복용';
  }
  function renderMeds(day) {
    const m = day.meds;
    const on = !!m.done;
    $('#medToggle').classList.toggle('on', on);
    $('#medTick').textContent = on ? '완료 ✓' : '미복용';
    $('#medState').textContent = on ? `복용 완료${m.time ? ' · ' + m.time : ''}` : '아직 미복용';
    const t = $('#medTime');
    // 날짜를 옮기면 이전 날짜의 시각이 칸에 남지 않도록 항상 그 날짜 값으로 맞춘다
    if (!on) {
      if (document.activeElement === t) t.blur();
      t.value = '';
    } else if (document.activeElement !== t) {
      t.value = m.time || '';
    }
    t.classList.toggle('hidden', !on);
    t.disabled = !on;
    $('#medPrint').textContent = on ? `💊 오늘 처방약 복용 · ${m.time || '시간 미기록'}` : '💊 오늘 처방약 미복용';
    const note = $('#medNote');
    if (document.activeElement !== note && note.value !== (day.meds.note || '')) note.value = day.meds.note || '';
  }
  function renderMeals(day) {
    const host = $('#mealList');
    host.innerHTML = MEALS.map(([k, l, c]) =>
      `<div class="meal-row ${c}">
         <span class="meal-tag">${l}</span>
         <input type="text" data-meal="${k}" maxlength="80" placeholder="${l} 메뉴" value="${esc(day.meals[k] || '')}">
       </div>`).join('');
    $$('input[data-meal]', host).forEach(inp => {
      let t = null;
      inp.addEventListener('input', () => {
        cancelDayEdit(t);
        t = deferDayEdit(async () => {
          day.meals[inp.dataset.meal] = inp.value.trim();
          await putDay(day);
        }, 450);
      });
    });
  }
  /* 기분·상태 이모티콘 — 탭 한 번으로 고르고, 같은 것을 다시 누르면 지운다 */
  /* ---------------- ⚡ 전기차 충전 금액 (일간) ---------------- */
  async function renderEv(day) {
    const input = $('#evCharge');
    if (!input) return;
    const v = evChargeOf(day);
    const val = v > 0 ? fmtThousands(String(v)) : '';
    if (document.activeElement !== input && input.value !== val) input.value = val;
    await paintEvMonth(day);
  }
  /** 그 달 누적·말일 합계 안내 — 입력하는 즉시 다시 센다 */
  async function paintEvMonth(day) {
    const head = $('#evMonthState'), line = $('#evMonthLine');
    if (!head || !day) return;
    const d = parseYmd(day.date);
    const year = d.getFullYear(), month = d.getMonth() + 1;
    const map = await evMonthDays(year, month);
    map[day.date] = day;                      // 지금 입력 중인 값도 바로 반영
    const s = evSumOf(map, year, month);
    const end = isMonthEnd(day.date);
    head.textContent = s.sum > 0
      ? `${month}월 ${end ? '합계' : '누적'} ${evWonText(s.sum)} · ${s.n}회`
      : '이번 달 기록 없음';
    if (line) {
      if (!(s.sum > 0)) line.textContent = '';
      else if (end) line.textContent = `오늘이 말일 — ${month}월 충전 합계 ${evWonText(s.sum)}로 결산됩니다`;
      else line.textContent = `${month}월 말일(${monthEndLabel(year, month)})에 이번 달 합계로 모아 보여 줍니다`;
    }
  }

  function renderMood(day) {
    const host = $('#moodRow');
    if (!host) return;
    const picked = moodKeysOf(day);
    host.innerHTML = MOODS.map(m => {
      const on = m.k === '' ? picked.length === 0 : picked.includes(m.k);
      return `<button type="button" class="mood-btn${m.k === '' ? ' none' : ''}${on ? ' on' : ''}" data-mood="${m.k}"
         aria-pressed="${on ? 'true' : 'false'}" title="${m.label}">
         <span class="e">${m.e}</span><span class="l">${m.label}</span>
       </button>`;
    }).join('');
    $$('.mood-btn', host).forEach(b => b.addEventListener('click', async () => {
      const cur = dayForEdit();
      if (!cur) return;
      const key = b.dataset.mood;
      const now = moodKeysOf(cur);
      // v1.3.6 — 여러 개를 켜고 끈다. ‘없음’을 누르면 모두 지운다
      let next;
      if (!key) next = [];
      else if (now.includes(key)) next = now.filter(k => k !== key);
      else next = now.concat([key]);
      setMoods(cur, next);
      await putDay(cur);
      if (state.dayData === cur) {
        renderMood(cur);
        paintMoodState(cur);
      }
    }));
    paintMoodState(day);
  }
  function paintMoodState(day) {
    const el = $('#moodState');
    if (!el) return;
    const list = moodOpts(day);
    el.textContent = list.length
      ? list.map(m => `${m.e} ${m.label}`).join(' · ') + (list.length > 1 ? ` (${list.length}개)` : '')
      : '터치해서 선택 · 여러 개 고를 수 있어요';
  }
  async function renderPhotoGrid(day) {
    const host = $('#photoGrid');
    const list = day.photos || [];
    if (!list.length) {
      host.innerHTML = `<div class="photo-empty">사진 없음 · ‘＋ 사진’으로 추가</div>`;
      return;
    }
    host.innerHTML = '';
    for (const p of list) {
      const u = await photoUrl(p.id, true);
      const el = document.createElement('div');
      el.className = 'photo-thumb';
      el.setAttribute('role', 'button');
      el.tabIndex = 0;
      el.innerHTML = u ? `<img src="${u}" data-pid="${esc(p.id)}" alt="">` : '';
      el.appendChild(makeThumbMove(() => openMovePhotoModal(p.id, day.date, 'day')));
      el.appendChild(makeThumbDelete(() => deleteDayPhoto(p.id)));
      el.addEventListener('click', () => openLightbox(list, list.findIndex(x => x.id === p.id), 'day'));
      el.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openLightbox(list, list.findIndex(x => x.id === p.id), 'day'); }
      });
      host.appendChild(el);
    }
  }
  async function openLightbox(list, idx, cat, ctx) {
    if (!list || !list.length) return;
    state.lightbox.list = list;
    state.lightbox.cat = cat || 'day';
    state.lightbox.ctx = ctx || null;
    state.lightbox.idx = Math.max(0, Math.min(idx, list.length - 1));
    $('#lightbox').classList.remove('hidden');
    lbReset();
    await paintLightbox();
  }
  async function paintLightbox() {
    const { list, idx } = state.lightbox;
    $('#lbCount').textContent = `${idx + 1} / ${list.length}`;
    // 📅 다른 날짜로 — 일간 사진·계좌 캡처에만 (주간/월별 메모 사진은 그 자리에 그대로)
    const mv = $('#lbMove');
    if (mv) {
      const cat = state.lightbox.cat || 'day';
      mv.hidden = !(cat === 'day' || cat === 'account');
    }
    const img = $('#lbImg');
    lb.s = 1; lb.x = 0; lb.y = 0;      // 사진을 바꾸면 늘 ’화면에 맞춤’부터
    lbTap = { t: 0, x: 0, y: 0 };
    lbMovedAt = 0;
    img.style.width = ''; img.style.height = '';    // 새 사진은 원래 크기로 두고 다시 잰다
    const u = await photoUrl(list[idx].id, false);
    img.src = u || '';
    await new Promise(res => {
      if (img.complete && img.naturalWidth) return res();
      img.onload = () => res();
      img.onerror = () => res();
    });
    lbMeasure();
    lbReset();
  }
  function closeLightbox() {
    $('#lightbox').classList.add('hidden');
    const img = $('#lbImg');
    lbReset();
    img.style.transform = '';
    img.src = '';
  }

  /* ---------------- 사진 크게 보기 — 두 손가락·더블탭·버튼 확대 (v1.3.3) ----------------
     사진을 누르면 화면 가득 열리고, 작은 글씨까지 읽도록 확대한다.
       · 두 손가락으로 벌리기/오므리기 (그 손가락 가운데를 기준으로 확대)
       · 두 번 톡 (더블탭) — 그 자리를 기준으로 2배 ↔ 화면 맞춤
       · 아래 [－] [＋] [1:1] [맞춤] 버튼, PC 에서는 마우스 휠
       · 확대한 뒤 한 손가락으로 끌어 옮긴다 (사진 밖으로는 나가지 않는다)
       · 배경을 누르거나 ✕ 로 닫는다
     사진의 폭·높이를 배율만큼 직접 키우고(다시 그리므로 원본 픽셀로 선명하다) 이동은 translate 로만 한다. */
  const lb = { s: 1, x: 0, y: 0, fitW: 0, fitH: 0, natW: 0, natH: 0, viewW: 0, viewH: 0, one: 1 };
  const LB_MAX_SIDE = 14;               // 확대 상한 (원본 1:1 의 몇 배까지)
  let lbTap = { t: 0, x: 0, y: 0 };
  let lbMovedAt = 0;                    // 방금 끌었/벌렸는가 — 그 뒤 생기는 click 으로 창이 닫히지 않게

  function lbTouched() { lbMovedAt = Date.now(); }
  /** 끌거나 벌린 직후의 click 은 무시한다 — 확대해 옮기다가 창이 닫히지 않도록 */
  function lbMovedRecently() { return Date.now() - lbMovedAt < 450; }
  /** 누른 지점이 지금 보이는 사진 위인가 — 사진을 톡한 것을 ’배경 탭’으로 오해하지 않게 */
  function lbHitImage(e) {
    const img = $('#lbImg');
    if (!img || typeof img.getBoundingClientRect !== 'function') return false;
    const r = img.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  }

  function lbReset() {
    lb.s = 1; lb.x = 0; lb.y = 0;
    lbTap = { t: 0, x: 0, y: 0 };
    lbMovedAt = 0;
    const img = $('#lbImg');
    if (img && lb.fitW > 0 && lb.fitH > 0) {
      img.style.width = lb.fitW.toFixed(2) + 'px';
      img.style.height = lb.fitH.toFixed(2) + 'px';
    }
    lbApply();
  }
  /** 지금 보이는 사진·판의 크기를 잰다 — 화면 맞춤(1배)·원본 1:1 배율의 기준이 된다 */
  function lbMeasure() {
    const img = $('#lbImg'), view = $('#lbView');
    if (!img || !view) return;
    lb.natW = img.naturalWidth || 0;
    lb.natH = img.naturalHeight || 0;
    lb.viewW = view.clientWidth || 0;
    lb.viewH = view.clientHeight || 0;
    if (!lb.natW || !lb.natH || !lb.viewW || !lb.viewH) {
      lb.fitW = lb.natW; lb.fitH = lb.natH; lb.one = 1;
      return;
    }
    // 화면에 꼭 맞는 크기(1배) — 이 크기에 배율을 곱해 사진의 폭·높이를 직접 바꿔 그린다
    const k = Math.min(lb.viewW / lb.natW, lb.viewH / lb.natH);
    lb.fitW = lb.natW * k;
    lb.fitH = lb.natH * k;
    const dpr = window.devicePixelRatio || 1;
    // 원본 1픽셀이 화면 1픽셀(device pixel)이 되는 배율 — 이게 [1:1]
    lb.one = 1 / (k * dpr);
    if (!(lb.one > 1)) lb.one = 1;
  }
  /** 확대 상한 — 원본 1:1 보다 조금 더, 최소 2배 */
  function lbMaxScale() {
    return Math.max(2, Math.min(LB_MAX_SIDE, lb.one * 1.6, lb.one + 4));
  }
  /** 지금 배율을 사진에 입힌다 — 판 밖으로 밀려나지 않게 자리를 잡아 준다.
      transform: scale 대신 **폭·높이를 직접 키운다.** 브라우저가 그 크기로 다시 그리면
      확대한 만큼 원본 픽셀로 선명하게 나온다(scale 은 처음 그린 작은 그림을 늘려 흐려질 수 있다). */
  function lbApply() {
    const img = $('#lbImg'), val = $('#lbZoomVal');
    if (!img) return;
    const maxX = Math.max(0, (lb.fitW * lb.s - lb.viewW) / 2);
    const maxY = Math.max(0, (lb.fitH * lb.s - lb.viewH) / 2);
    lb.x = Math.min(maxX, Math.max(-maxX, lb.x));
    lb.y = Math.min(maxY, Math.max(-maxY, lb.y));
    if (lb.s <= 1.001) { lb.x = 0; lb.y = 0; }
    if (lb.fitW > 0 && lb.fitH > 0) {
      img.style.width = (lb.fitW * lb.s).toFixed(2) + 'px';
      img.style.height = (lb.fitH * lb.s).toFixed(2) + 'px';
    }
    img.style.transform = `translate(calc(-50% + ${lb.x.toFixed(1)}px), calc(-50% + ${lb.y.toFixed(1)}px))`;
    if (val) {
      const nearOne = Math.abs(lb.s - lb.one) <= Math.max(0.02, lb.one * 0.02);
      val.textContent = lb.s <= 1.001 ? '맞춤' : (nearOne ? '1:1' : Math.round(lb.s * 100) + '%');
    }
    const bar = $('#lbZoomBar');
    if (bar) bar.classList.toggle('zoomed', lb.s > 1.001);
  }
  /** [x,y] 지점을 기준으로 [s] 배까지 확대·축소 — 그 지점의 내용이 제자리에 머문다 */
  function lbZoomTo(s, clientX, clientY) {
    const view = $('#lbView');
    if (!view) return;
    const r = view.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const px = (typeof clientX === 'number') ? clientX : cx;
    const py = (typeof clientY === 'number') ? clientY : cy;
    const before = lb.s || 1;
    const next = Math.min(lbMaxScale(), Math.max(1, s));
    if (Math.abs(next - before) < 0.001) return;
    lb.x = px - cx - (px - cx - lb.x) * (next / before);
    lb.y = py - cy - (py - cy - lb.y) * (next / before);
    lb.s = next;
    lbApply();
  }
  /** 두 번 톡 — 화면 맞춤 ↔ 2배(원본이 작으면 1:1) */
  function lbTapAt(ev) {
    const now = Date.now();
    const dbl = (now - lbTap.t < 420) && Math.hypot(ev.clientX - lbTap.x, ev.clientY - lbTap.y) < 44;
    if (!dbl) { lbTap = { t: now, x: ev.clientX, y: ev.clientY }; return; }
    lbTap = { t: 0, x: 0, y: 0 };
    if (lb.s > 1.05) { lb.s = 1; lb.x = 0; lb.y = 0; lbApply(); }
    else lbZoomTo(Math.max(2, lb.one), ev.clientX, ev.clientY);
  }
  /** 사진 판의 손가락·마우스 — 끌어 옮기기 · 두 손가락 확대 · 더블탭 · 휠 */
  function bindLightboxZoom() {
    const view = $('#lbView');
    if (!view) return;
    const pts = new Map();
    let g = null;                    // 진행 중인 동작 { kind:'pan'|'pinch', … }
    const midOf = () => {
      const a = [...pts.values()];
      if (a.length < 2) return { x: a[0] ? a[0].x : 0, y: a[0] ? a[0].y : 0 };
      return { x: (a[0].x + a[1].x) / 2, y: (a[0].y + a[1].y) / 2 };
    };
    const distOf = () => {
      const a = [...pts.values()];
      return (a.length < 2) ? 0 : Math.hypot(a[0].x - a[1].x, a[0].y - a[1].y);
    };
    view.addEventListener('pointerdown', ev => {
      if (ev.target && ev.target.closest && ev.target.closest('button')) return;
      if (ev.pointerType === 'mouse' && ev.button !== 0) return;
      pts.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      try { view.setPointerCapture(ev.pointerId); } catch (e) { /* 무시 */ }
      lbMeasure();                      // 회전·창 크기가 바뀌었을 수 있다
      if (pts.size === 1) {
        g = { kind: 'pan', sx: ev.clientX, sy: ev.clientY, x0: lb.x, y0: lb.y, moved: false };
      } else if (pts.size === 2) {
        const m = midOf();
        g = { kind: 'pinch', d0: distOf(), s0: lb.s, m0: m, x0: lb.x, y0: lb.y };
        lbTouched();
      }
    });
    view.addEventListener('pointermove', ev => {
      if (!pts.has(ev.pointerId) || !g) return;
      pts.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (g.kind === 'pan' && pts.size === 1) {
        const dx = ev.clientX - g.sx, dy = ev.clientY - g.sy;
        if (!g.moved && Math.hypot(dx, dy) < 4) return;
        g.moved = true;
        lbTouched();
        lb.x = g.x0 + dx; lb.y = g.y0 + dy;
        lbApply();
      } else if (g.kind === 'pinch' && pts.size >= 2) {
        const d = distOf();
        const m = midOf();
        const r = view.getBoundingClientRect();
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const next = Math.min(lbMaxScale(), Math.max(1, g.s0 * (d / (g.d0 || 1))));
        lb.x = m.x - cx - (g.m0.x - cx - g.x0) * (next / g.s0);
        lb.y = m.y - cy - (g.m0.y - cy - g.y0) * (next / g.s0);
        lb.s = next;
        g.moved = true;
        lbTouched();
        lbApply();
      }
    });
    const end = ev => {
      if (!pts.has(ev.pointerId)) return;
      const was = g;
      const single = pts.size === 1;
      pts.delete(ev.pointerId);
      if (pts.size === 1) {             // 두 손가락 중 하나를 떼면 남은 손가락으로 이어서 옮긴다
        const a = [...pts.values()][0];
        g = { kind: 'pan', sx: a.x, sy: a.y, x0: lb.x, y0: lb.y, moved: true };
        return;
      }
      if (pts.size === 0) {
        g = null;
        if (single && was && was.kind === 'pan' && !was.moved && ev.type === 'pointerup') lbTapAt(ev);
      }
    };
    view.addEventListener('pointerup', end);
    view.addEventListener('pointercancel', end);
    // PC — 마우스 휠로 확대·축소
    view.addEventListener('wheel', ev => {
      ev.preventDefault();
      lbZoomTo(lb.s * (ev.deltaY < 0 ? 1.18 : 1 / 1.18), ev.clientX, ev.clientY);
    }, { passive: false });
  }

  /* ---------------- 사진 삭제 (한 번 누르면 바로) ----------------
     썸네일 우측 위 ✕, 전체화면의 🗑, 월별 메모 사진의 ✕ 모두 확인 창 없이
     바로 지우고 화면을 다시 그린다. 잠깐 뜨는 [되돌리기]로 살릴 수 있다. */
  function makeThumbDelete(onDelete) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'thumb-del';
    b.setAttribute('aria-label', '이 사진 삭제');
    b.title = '삭제';
    b.textContent = '✕';
    b.addEventListener('pointerdown', e => e.stopPropagation());
    b.addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      onDelete();
    });
    return b;
  }
  /** 썸네일 좌측 위 📅 — 이 사진을 다른 날짜로 옮기거나 복사한다 (v1.4.0) */
  function makeThumbMove(onPick) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'thumb-move';
    b.setAttribute('aria-label', '이 사진을 다른 날짜로');
    b.title = '다른 날짜로 이동·복사';
    b.textContent = '📅';
    b.addEventListener('pointerdown', e => e.stopPropagation());
    b.addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      onPick();
    });
    return b;
  }

  /* ---------------- 사진을 다른 날짜로 옮기기·복사하기 (v1.4.0) ----------------
     일간 사진 목록·계좌 캡처·사진 크게 보기에서 📅 를 누르면 날짜를 골라
       · 이동 — 그 날짜에서 빼고 새 날짜에 넣는다 (사진 원본의 day 도 새 날짜로)
       · 복사 — 사진을 하나 더 담아 새 날짜에 넣는다 (원래 날짜 그대로)
     저장은 날 기록 그대로라 폰↔PC 동기화에도 바로 실려 간다. */
  let movePhotoState = null;
  function openMovePhotoModal(pid, fromDate, cat) {
    const modal = $('#movePhotoModal');
    const inp = $('#movePhotoDate');
    if (!modal || !inp || !pid || !fromDate) return;
    movePhotoState = { pid: String(pid), fromDate: String(fromDate), cat: cat || 'day' };
    inp.value = String(fromDate);
    const body = $('#movePhotoBody');
    if (body) {
      body.innerHTML = `${esc(searchDayLabel(fromDate))} 사진입니다.<br>날짜를 고른 뒤 <b>이동</b> 또는 <b>복사</b>를 누르세요.`;
    }
    modal.classList.remove('hidden');
  }
  function closeMovePhotoModal() {
    const modal = $('#movePhotoModal');
    if (modal) modal.classList.add('hidden');
  }
  /** 그 날 기록에서 사진 목록(일반/계좌)을 꺼낸다 */
  function photoListOf(day, cat) {
    if (!day) return [];
    if (cat === 'account') {
      if (!day.account || typeof day.account !== 'object') day.account = { amount: '', profit: '', pension: '', isa: '', note: '', photos: [], index: null };
      if (!Array.isArray(day.account.photos)) day.account.photos = [];
      return day.account.photos;
    }
    if (!Array.isArray(day.photos)) day.photos = [];
    return day.photos;
  }
  async function transferPhotoToDate(mode) {
    const st = movePhotoState;
    const inp = $('#movePhotoDate');
    const target = inp ? String(inp.value || '').trim() : '';
    if (!st) return;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(target)) { toast('옮길 날짜를 골라 주세요', 2600); return; }
    if (target === st.fromDate) { toast('같은 날짜입니다 — 다른 날짜를 골라 주세요', 2800); return; }
    const copy = mode === 'copy';
    closeMovePhotoModal();
    busy(true, copy ? '사진을 복사하는 중…' : '사진을 옮기는 중…');
    try {
      const src = await getDay(st.fromDate);
      const srcList = photoListOf(src, st.cat);
      const idx = srcList.findIndex(p => p.id === st.pid);
      if (idx < 0) { toast('사진을 찾지 못했습니다 — 화면을 새로 고쳐 보세요', 3200); return; }
      const meta = Object.assign({}, srcList[idx]);
      const rec = await getPhoto(st.pid);
      const tgt = await getDay(target);
      const tgtList = photoListOf(tgt, st.cat);
      let placedId = st.pid;
      if (copy) {
        if (!rec || !rec.blob) throw new Error('사진 원본을 읽지 못했습니다');
        placedId = 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        await putPhoto(Object.assign({}, rec, { id: placedId, day: target, ts: Date.now() }));
      } else {
        srcList.splice(idx, 1);
        if (rec) await putPhoto(Object.assign({}, rec, { day: target }));
      }
      const placed = { id: placedId, w: Number(meta.w) || 0, h: Number(meta.h) || 0, ts: Number(meta.ts) || Date.now() };
      tgtList.push(placed);
      if (mode === 'move') await putDay(src);
      await putDay(tgt);
      // 화면에 들고 있는 기록도 함께 맞춘다
      if (state.weekDays) { delete state.weekDays[st.fromDate]; delete state.weekDays[target]; }
      if (state.dayData && state.dayData.date === st.fromDate) state.dayData = src;
      if (state.dayData && state.dayData.date === target) state.dayData = tgt;
      if (state.view === 'day' && state.dayData) {
        await renderPhotoGrid(state.dayData);
        await renderAccPhotos(state.dayData);
      }
      revokeAll();
      const label = searchDayLabel(target);
      toast(`${label}로 ${copy ? '복사' : '이동'}했습니다`, 3200);
      if (!copy) {
        // [되돌리기] — 원래 날짜로 되돌린다
        setTimeout(() => {
          toastUndo(`${label}로 옮겼습니다`, async () => {
            const s2 = await getDay(st.fromDate);
            const t2 = await getDay(target);
            const tl = photoListOf(t2, st.cat);
            const i2 = tl.findIndex(p => p.id === placedId);
            if (i2 >= 0) tl.splice(i2, 1);
            photoListOf(s2, st.cat).splice(Math.min(idx, photoListOf(s2, st.cat).length), 0, meta);
            const r2 = await getPhoto(placedId);
            if (r2) await putPhoto(Object.assign({}, r2, { day: st.fromDate }));
            await putDay(s2); await putDay(t2);
            if (state.weekDays) { delete state.weekDays[st.fromDate]; delete state.weekDays[target]; }
            if (state.dayData && (state.dayData.date === st.fromDate || state.dayData.date === target)) {
              state.dayData = await getDay(state.dayData.date);
              await renderPhotoGrid(state.dayData);
              await renderAccPhotos(state.dayData);
            }
          }, 8000);
        }, 60);
      }
    } catch (e) {
      toast((copy ? '복사' : '이동') + '하지 못했습니다: ' + e.message, 4000);
    } finally { busy(false); }
  }

  function toastUndo(msg, onUndo, ms) {
    const el = $('#toast');
    el.innerHTML = `<span>${esc(msg)}</span><button type="button" class="toast-undo">되돌리기</button>`;
    el.classList.remove('hidden');
    clearTimeout(toast._t);
    let done = false;
    const close = () => { if (done) return; done = true; el.classList.add('hidden'); el.innerHTML = ''; };
    const btn = $('.toast-undo', el);
    if (btn) btn.addEventListener('click', async e => {
      e.stopPropagation();
      if (done) return;
      done = true;
      el.classList.add('hidden');
      el.innerHTML = '';
      try { await onUndo(); toast('되돌렸습니다', 1800); } catch (err) { toast('되돌리지 못했습니다', 2600); }
    });
    toast._t = setTimeout(close, ms || 6000);
  }
  /** 사진 한 장을 지우고 다시 그린다. restore 는 [되돌리기] 때 할 일. */
  async function removePhotoNow(id, restore, rerender) {
    const rec = await getPhoto(id);
    await deletePhoto(id);
    revokeAll();
    if (rerender) { try { await rerender(); } catch (e) { /* 화면 갱신 실패는 다음 그리기에서 바로잡힌다 */ } }
    toastUndo('사진을 삭제했습니다', async () => {
      if (rec) await putPhoto(rec);
      revokeAll();
      if (restore) await restore();
    });
  }
  async function deleteDayPhoto(id) {
    const day = state.dayData;
    if (!day) return;
    const list = day.photos || [];
    const idx = list.findIndex(p => p.id === id);
    const meta = idx >= 0 ? list[idx] : null;
    day.photos = list.filter(p => p.id !== id);
    await putDay(day);
    closeLightbox();
    await removePhotoNow(id, async () => {
      if (meta) day.photos.splice(Math.min(Math.max(idx, 0), day.photos.length), 0, meta);
      await putDay(day);
      await renderPhotoGrid(day);
    }, () => renderPhotoGrid(day));
  }
  async function deleteAccPhoto(id) {
    const day = state.dayData;
    if (!day) return;
    const list = (day.account && day.account.photos) || [];
    const idx = list.findIndex(p => p.id === id);
    const meta = idx >= 0 ? list[idx] : null;
    day.account.photos = list.filter(p => p.id !== id);
    await putDay(day);
    closeLightbox();
    await removePhotoNow(id, async () => {
      if (meta) day.account.photos.splice(Math.min(Math.max(idx, 0), day.account.photos.length), 0, meta);
      await putDay(day);
      await renderAccPhotos(day);
    }, () => renderAccPhotos(day));
  }
  async function deleteMemoPhoto(item) {
    const rec = state.memo.rec;
    if (!rec || !item) return;
    const idx = rec.items.findIndex(i => i.id === item.id);
    rec.items = rec.items.filter(i => i.id !== item.id);
    state.memo.sel = null;
    await putMemo(rec);
    closeLightbox();
    await removePhotoNow(item.photoId, async () => {
      rec.items.splice(Math.min(Math.max(idx, 0), rec.items.length), 0, item);
      await putMemo(rec);
      await paintMemo();
      updateMemoTools();
    }, async () => { await paintMemo(); updateMemoTools(); });
  }

  /* ---------------- 월간 (한 달 달력) — v1.6.0 --------------
     날짜 칸 하나에 그날의 근무현황·날씨·기분·일정·일지·메모와 사진·필기 유무를 모아 보여 준다.
     칸을 누르면 그날 일간으로 들어간다. 폰처럼 칸이 좁은 화면에서는 아래에 ‘이 달 기록’ 목록을 붙여,
     글자를 억지로 줄이지 않고도 그 달의 일정을 한눈에 읽을 수 있게 한다. */
  const SHIFT_MINI = {
    morning: '오전', afternoon: '오후', holiday: '휴일', vacation: '휴가',
    halfpm: '반차', off: '휴무', night: '야간', sick: '병가'
  };
  /** 'YYYY-MM' → 그 달 1일 */
  function monthFirstOf(key) {
    const parts = String(key || '').split('-').map(Number);
    const now = new Date();
    return new Date(parts[0] || now.getFullYear(), (parts[1] || now.getMonth() + 1) - 1, 1);
  }
  function monthKeyOf(d) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; }
  /** 달력에 들어갈 날짜들 — 일요일부터, 앞뒤 빈 칸은 이웃 달 날짜로 채운다 */
  function monthDaysGrid(first) {
    const start = addDays(first, -first.getDay());
    const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
    const total = Math.ceil((last.getDate() + first.getDay()) / 7) * 7;
    const out = [];
    for (let i = 0; i < total; i++) out.push(addDays(start, i));
    return out;
  }
  /** 그날 칸에 적을 근무현황 — 좁은 칸에는 두 글자(오전·오후·휴무 …) */
  function shiftMiniOf(day) {
    if (!dayFieldsOn('shift') || !day.shift || !SHIFTS[day.shift]) return null;
    return { label: SHIFTS[day.shift].label, mini: SHIFT_MINI[day.shift] || SHIFTS[day.shift].label, cls: SHIFTS[day.shift].cls };
  }
  function monthCellHtml(day, date, isToday, opts) {
    opts = opts || {};
    const out = date.getMonth() !== opts.month;
    const wd = date.getDay();
    const ds = ymd(date);
    const compact = !!opts.compact;
    const cls = ['mo-cell'];
    if (out) cls.push('out');
    if (isToday) cls.push('today');
    if (wd === 0) cls.push('sun');
    if (wd === 6) cls.push('sat');
    const we = dayFieldsOn('weather') ? WEATHERS.find(w => w.k === day.weather) : null;
    const sh = shiftMiniOf(day);
    const hol = holidayNameOf(ds, day);
    const moods = dayFieldsOn('mood') ? moodOpts(day) : [];
    const parts = [];

    // 날짜 머리 — 날짜 · 요일 · 날씨 (v1.7.3: 넓은 화면에서는 근무형태·기분·공휴일도 이 줄에 함께)
    const sub = [];
    if (sh) sub.push(`<span class="mo-sh ${sh.cls}" title="${sh.label}">${sh.mini}</span>`);
    if (moods.length) sub.push(`<span class="mo-mood" title="${moodTitle(day)}">${moodEmojis(day, 2)}</span>`);
    if (hol) sub.push(`<span class="mo-hol">${esc(hol)}</span>`);
    // 컴퓨터(넓은 화면)에서는 날짜·요일·날씨 뒤에 근무형태·이모티콘·공휴일·오늘을 한 줄로 몰고,
    // 그만큼 비워지는 둘째 줄 자리에 일정을 더 많이 보여 준다.
    // 폰(좁은 칸)은 지금처럼 둘째 줄(.mo-csub)로 나눈다.
    parts.push('<div class="mo-chead">' +
      `<span class="mo-dnum">${date.getDate()}</span>` +
      `<span class="mo-dwd">${WEEKDAYS[wd]}</span>` +
      (we ? `<span class="mo-we" title="${we.label}">${we.e}</span>` : '') +
      (!compact ? sub.join('') : '') +
      (isToday ? '<span class="mo-today">오늘</span>' : '') +
      '</div>');
    // 둘째 줄 — 폰(좁은 칸)에서만 근무현황 · 기분 · 공휴일 (글자가 잘리지 않게 두 글자로)
    if (compact && sub.length) parts.push('<div class="mo-csub">' + sub.join('') + '</div>');

    // 꼬리 표시에 쓸 것들 — 사진 장수 · 일지 · 손글씨/필기
    const nPhoto = dayFieldsOn('photos') ? (day.photos || []).length : 0;
    const nSched = dayFieldsOn('schedule') ? (day.schedules || []).length : 0;
    const nJournal = dayFieldsOn('journal') ? journalOf(day).length : 0;
    const hasInk = dayFieldsOn('draw') && (drawHasInk(day.draw) || drawHasInk(day.weekMemo && day.weekMemo.draw));

    if (compact) {
      // 좁은 칸 — 글자를 구겨 넣는 대신 ‘무엇이 있는지’만 점으로 보여 주고,
      // 실제 내용은 아래 ‘이 달 기록’ 목록과 칸을 눌러 여는 일간에서 읽는다.
      const dots = [];
      if (nSched) dots.push(`<span class="mo-dot sch" title="일정 ${nSched}건"></span>`);
      if (nJournal) dots.push(`<span class="mo-dot jn" title="일지 ${nJournal}건"></span>`);
      if (nPhoto) dots.push(`<span class="mo-dot ph" title="사진 ${nPhoto}장"></span>`);
      if (hasInk) dots.push(`<span class="mo-dot ink" title="손글씨·필기 있음"></span>`);
      parts.push('<div class="mo-cbody"><div class="mo-dots">' + dots.join('') + '</div></div>');
      return `<button type="button" class="${cls.join(' ')}" data-date="${ds}"` +
        ` aria-label="${date.getMonth() + 1}월 ${date.getDate()}일 ${WEEKDAYS[wd]}요일 일간 보기${nSched ? ' · 일정 ' + nSched + '건' : ''}${nPhoto ? ' · 사진 ' + nPhoto + '장' : ''}">` +
        parts.join('') + '</button>';
    }

    // 본문 — 일정(시간 + 이름) · 일지 · 메모 첫 줄
    const body = [];
    if (nSched) {
      const list = day.schedules.slice().sort((a, b) => String(a.time || '').localeCompare(String(b.time || '')));
      const max = opts.maxSched || 3;
      list.slice(0, max).forEach(s => {
        body.push(`<div class="mo-sch${s.done ? ' done' : ''}">` +
          (s.time ? `<b>${esc(s.time)}</b>` : '') + `<span>${esc(s.title || '')}</span></div>`);
      });
      if (list.length > max) body.push(`<div class="mo-more">일정 +${list.length - max}</div>`);
    }
    if (dayFieldsOn('journal')) {
      const all = journalOf(day);
      const maxJ = opts.maxJournal || 1;
      all.slice(0, maxJ).forEach(j => {
        const t = journalLineText(j);
        if (t) body.push(`<div class="mo-jn">${j.time ? `<i>${esc(j.time)}</i>` : ''}<span>${esc(t)}</span></div>`);
      });
      if (all.length > maxJ) body.push(`<div class="mo-more">일지 +${all.length - maxJ}</div>`);
    }
    if (dayFieldsOn('memo')) {
      const memo = String(day.memo || '').replace(/\s*\n+\s*/g, ' ').trim();
      if (memo) body.push(`<div class="mo-memo">${esc(memo.length > 40 ? memo.slice(0, 40) + '…' : memo)}</div>`);
    }
    parts.push('<div class="mo-cbody">' + (body.join('') || '<div class="mo-blank"></div>') + '</div>');

    // 꼬리 — 사진 장수 · 손글씨/필기 유무 (내용은 칸을 눌러 일간에서 본다)
    const marks = [];
    if (nPhoto) marks.push(`<span class="mo-mk ph" title="사진 ${nPhoto}장">📷 ${nPhoto}</span>`);
    if (hasInk) marks.push('<span class="mo-mk ink" title="손글씨·필기 있음">✍️</span>');
    if (marks.length) parts.push('<div class="mo-cmark">' + marks.join('') + '</div>');

    return `<button type="button" class="${cls.join(' ')}" data-date="${ds}"` +
      ` aria-label="${date.getMonth() + 1}월 ${date.getDate()}일 ${WEEKDAYS[wd]}요일 일간 보기">` +
      parts.join('') + '</button>';
  }
  async function renderMonth() {
    const grid = $('#moGrid');
    if (!grid) return;
    const first = monthFirstOf(state.monthFirst);
    state.monthFirst = monthKeyOf(first);
    const days = monthDaysGrid(first);
    const map = await getDaysRange(ymd(days[0]), ymd(days[days.length - 1]));
    const tstr = todayStr();
    const narrow = window.innerWidth < 560;
    const opts = { month: first.getMonth(), compact: narrow, maxSched: narrow ? 2 : 7, maxJournal: narrow ? 1 : 2 };
    const cells = [];
    const agenda = [];
    let recDays = 0, photos = 0, scheds = 0;
    for (const d of days) {
      const ds = ymd(d);
      const day = map[ds] || emptyDay(ds);
      cells.push(monthCellHtml(day, d, ds === tstr, opts));
      if (d.getMonth() !== first.getMonth()) continue;
      if (dayHasData(day)) recDays++;
      photos += (day.photos || []).length;
      scheds += (day.schedules || []).length;
      // 이 달 기록 목록 — 폰에서는 이 줄들이 칸 대신 읽어 준다
      const rows = [];
      if (dayFieldsOn('schedule')) {
        (day.schedules || []).slice().sort((a, b) => String(a.time || '').localeCompare(String(b.time || '')))
          .forEach(s => rows.push(`${s.time ? s.time + ' ' : ''}${s.title || ''}`));
      }
      if (dayFieldsOn('journal')) journalOf(day).forEach(j => { const t = journalLineText(j); if (t) rows.push('📔 ' + t); });
      const mark = [];
      if (dayFieldsOn('photos') && (day.photos || []).length) mark.push('📷' + day.photos.length);
      if (dayFieldsOn('draw') && (drawHasInk(day.draw) || drawHasInk(day.weekMemo && day.weekMemo.draw))) mark.push('✍️');
      if (rows.length) {
        agenda.push(`<button type="button" class="mo-ag" data-date="${ds}">` +
          `<span class="mo-ag-d">${d.getMonth() + 1}.${pad(d.getDate())}<i>${WEEKDAYS[d.getDay()]}</i></span>` +
          `<span class="mo-ag-t">${esc(rows[0])}</span>` +
          (rows.length > 1 ? `<span class="mo-ag-n">+${rows.length - 1}</span>` : '') +
          (mark.length ? `<span class="mo-ag-m">${mark.join(' ')}</span>` : '') +
          '</button>');
      }
    }
    grid.innerHTML = cells.join('');
    const wd = $('#moWeekdays');
    if (wd) wd.innerHTML = WEEKDAYS.map((w, i) => `<span class="mo-wname${i === 0 ? ' sun' : (i === 6 ? ' sat' : '')}">${w}</span>`).join('');
    const ag = $('#moAgenda');
    if (ag) ag.innerHTML = agenda.join('');
    const foot = $('#moFoot');
    if (foot) {
      foot.textContent = `기록 ${recDays}일 · 일정 ${scheds}건 · 사진 ${photos}장 · 칸을 누르면 그날 일간으로 이동합니다`;
    }
    $$('#monthView .mo-cell, #monthView .mo-ag').forEach(b => {
      b.addEventListener('click', () => { openDay(b.dataset.date).catch(() => {}); });
    });
    updateHeader();
  }
  function monthStep(n) {
    const d = monthFirstOf(state.monthFirst);
    state.monthFirst = monthKeyOf(new Date(d.getFullYear(), d.getMonth() + n, 1));
    renderMonth().catch(() => {});
  }

  /* ---------------- 이동 ---------------- */
  function navPrev() {
    if (state.view === 'month') { monthStep(-1); return; }
    if (state.view === 'week') {
      if (state.weekMode === 'diary') { diaryGoPrev(); return; }
      state.weekStart = addDays(state.weekStart, -7);
      renderWeek();
    } else if (state.view === 'memo') {
      const ym = memoYearMonth(state.memoMonth);
      const d = new Date(ym.year, ym.month - 2, 1);
      state.memoMonth = memoMonthKey(d);
      state.memo.sel = null;
      renderMemo();
    } else {
      openDay(ymd(addDays(parseYmd(state.day), -1)));
    }
  }
  function navNext() {
    if (state.view === 'month') { monthStep(1); return; }
    if (state.view === 'week') {
      if (state.weekMode === 'diary') { diaryGoNext(); return; }
      state.weekStart = addDays(state.weekStart, 7);
      renderWeek();
    } else if (state.view === 'memo') {
      const ym = memoYearMonth(state.memoMonth);
      const d = new Date(ym.year, ym.month, 1);
      state.memoMonth = memoMonthKey(d);
      state.memo.sel = null;
      renderMemo();
    } else {
      openDay(ymd(addDays(parseYmd(state.day), 1)));
    }
  }
  function goToday() {
    const now = new Date();
    state.weekStart = weekStartOfDate(now);
    state.memoMonth = memoMonthKey(now);
    state.monthFirst = monthKeyOf(now);
    state.diaryPage = 'week';
    state.diaryMonth = '';
    if (state.view === 'day') return openDay(todayStr());
    if (state.view === 'memo') return renderMemo();
    if (state.view === 'month') return renderMonth();
    return renderWeek();
  }

  /* ---------------- 🔍 내용 검색 (v1.3.1) ----------------
     전체 날짜의 일간 기록(일정·할일·메모·식단·근무현황·날씨/기온·⚡충전·약·기분·계좌 메모)과
     월별 메모(한 줄 메모·글상자)를 한 번에 찾는다. 대소문자 구분 없이 한글·영문·숫자 모두.
     결과는 날짜·달별로 묶어 최신(가까운) 순으로 보여 주고, 누르면 그 날짜/그 달로 이동한다. */
  const SEARCH_MAX_ROWS = 300;
  const SEARCH_META_DEFAULT = '검색어를 입력하면 전체 날짜의 일간 기록과 1~12월 메모에서 한 번에 찾습니다.';
  const searchState = { q: '', scope: 'all', year: '', seq: 0 };

  /** 지금 보고 있는 화면의 해 — 검색을 열면 이 해가 기본으로 골라진다 */
  function viewYear() {
    try {
      if (state.view === 'month') return monthFirstOf(state.monthFirst).getFullYear();
      if (state.view === 'memo') return memoYearMonth(state.memoMonth).year;
      if (state.view === 'week') {
        if (state.weekMode === 'diary' && state.diaryPage === 'memo' && state.diaryMonth) {
          return memoYearMonth(state.diaryMonth).year;
        }
        return state.weekStart.getFullYear();
      }
      return parseYmd(state.day || todayStr()).getFullYear();
    } catch (e) { return new Date().getFullYear(); }
  }
  /** 연도 목록 — 기록이 있는 해 + 지금 보는 해 + 올해 (최근 해부터) */
  async function fillSearchYears(days, memos) {
    const sel = $('#searchYear');
    if (!sel) return;
    const years = new Set();
    (days || []).forEach(d => { const y = String(d.date || '').slice(0, 4); if (/^\d{4}$/.test(y)) years.add(y); });
    (memos || []).forEach(m => { const y = String(m.month || '').slice(0, 4); if (/^\d{4}$/.test(y)) years.add(y); });
    years.add(String(viewYear()));
    years.add(String(new Date().getFullYear()));
    const list = Array.from(years).sort().reverse();
    if (!list.includes(searchState.year)) searchState.year = String(viewYear());
    const sig = list.join(',');
    if (sel.dataset.sig !== sig) {
      sel.innerHTML = list.map(y => `<option value="${y}">${y}년</option>`).join('');
      sel.dataset.sig = sig;
    }
    sel.value = searchState.year;
  }

  function searchTerms(q) {
    return String(q == null ? '' : q).toLowerCase().replace(/\s+/g, ' ').trim().split(' ').filter(Boolean);
  }
  function searchEscRe(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function searchHas(text, terms) {
    if (!text) return false;
    const t = String(text).toLowerCase();
    return terms.every(term => t.indexOf(term) >= 0);
  }
  /** 일치한 곳이 보이도록 앞뒤를 잘라 내고, 찾은 글자를 <mark> 로 강조한다 */
  function searchSnippet(text, terms, width) {
    const src = String(text == null ? '' : text).replace(/\s+/g, ' ').trim();
    if (!src) return '';
    if (!terms.length) return esc(src.length > (width || 72) ? src.slice(0, width || 72) + '…' : src);
    const low = src.toLowerCase();
    let at = -1;
    terms.forEach(term => { const i = low.indexOf(term); if (i >= 0 && (at < 0 || i < at)) at = i; });
    const W = width || 72;
    let start = 0, end = src.length;
    if (src.length > W) {
      start = Math.max(0, (at < 0 ? 0 : at) - Math.floor(W / 3));
      end = Math.min(src.length, start + W);
      if (end === src.length) start = Math.max(0, end - W);
    }
    const piece = src.slice(start, end);
    const re = new RegExp('(' + terms.map(searchEscRe).join('|') + ')', 'gi');
    let html = '';
    piece.split(re).forEach((p, i) => { html += (i % 2) ? '<mark>' + esc(p) + '</mark>' : esc(p); });
    return (start > 0 ? '…' : '') + html + (end < src.length ? '…' : '');
  }

  const SEARCH_MEAL_LABEL = { breakfast: '식단·아침', lunch: '식단·점심', dinner: '식단·저녁', snack: '식단·간식' };

  /** 하루 기록에서 찾은 곳 — kind 는 이동할 때 어느 칸을 짚어 줄지 정한다 */
  function daySearchHits(day, terms) {
    const hits = [];
    const add = (kind, label, match, opt) => {
      if (!searchHas(match, terms)) return;
      const o = opt || {};
      hits.push({
        kind: kind, label: label,
        snippet: o.snippet || searchSnippet(o.show != null ? o.show : match, terms),
        schedId: o.schedId || '',
        itemId: o.itemId || ''
      });
    };
    (day.schedules || []).forEach(s => {
      const title = String(s.title || '');
      if (!title) return;
      add(s.done ? 'todo' : 'sched', s.done ? '할일' : '일정',
        (s.time ? s.time + ' ' : '') + title, { schedId: s.id || '' });
    });
    add('memo', '메모', day.memo);
    // 📔 일일일지 (v1.5.9) — 항목마다 따로 찾고, 누르면 그 항목 줄로 간다
    journalOf(day).forEach(j => {
      const body = [j.title, j.text].filter(Boolean).join(' ').trim();
      if (!body) return;
      add('journal', '일지', (j.time ? j.time + ' ' : '') + body, { itemId: j.id || '' });
    });
    // v1.5.4 — 주간 종이 왼쪽 위 MEMO 칸의 글도 찾는다 (사진 자리 좌표는 글자가 아니라 검색 대상이 아니다)
    if (day.weekMemo && typeof day.weekMemo === 'object') {
      const wmNote = normalizeWeekMemo(day.weekMemo).note;
      if (wmNote) add('weekmemo', '주간 메모', wmNote);
    }
    MEAL_KEYS.forEach(k => {
      if (day.meals && day.meals[k]) add('meal', SEARCH_MEAL_LABEL[k] || '식단', day.meals[k]);
    });
    if (day.shift && SHIFTS[day.shift]) add('shift', '근무현황', SHIFTS[day.shift].label);
    const w = day.weather ? WEATHERS.find(x => x.k === day.weather) : null;
    if (w) add('weather', '날씨', w.label);
    add('temp', '기온 메모', day.temp);
    const evN = evChargeOf(day);
    if (evN > 0) {
      const won = evWonText(evN);
      if (searchHas(won + ' ' + String(evN), terms)) {
        hits.push({ kind: 'ev', label: '⚡ 충전', snippet: '<mark>' + esc(won) + '</mark>', schedId: '' });
      }
    }
    if (day.meds && day.meds.done) add('med', '약 복용', '복용 ' + (day.meds.time || ''));
    if (day.meds && day.meds.note) add('mednote', '약 메모', day.meds.note);
    const moodLabels = moodOpts(day).map(m => m.label);
    if (moodLabels.length) add('mood', '기분', moodLabels.join(' · '));
    if (day.account && day.account.note) add('accnote', '계좌 메모', day.account.note);
    return hits;
  }

  /** 월별 메모에서 찾은 곳 — 글상자는 itemId 로 그 상자를 짚어 준다 */
  function memoSearchHits(rec, terms) {
    const hits = [];
    if (searchHas(rec.note, terms)) {
      hits.push({ kind: 'memonote', label: '한 줄 메모', itemId: '', snippet: searchSnippet(rec.note, terms) });
    }
    (rec.items || []).forEach(it => {
      if (it.type !== 'note' || !it.text) return;
      if (!searchHas(it.text, terms)) return;
      hits.push({ kind: 'memobox', label: '글상자', itemId: it.id, snippet: searchSnippet(it.text, terms) });
    });
    return hits;
  }

  function searchDayLabel(dateStr) {
    const d = parseYmd(dateStr);
    return `${dateStr} (${WEEKDAYS[d.getDay()]})`;
  }
  /** 그 일요일 키가 속한 ‘주’의 해 — 주간 장의 연도 색인(목요일 기준)과 같은 잣대.
      연말·연초 경계 주는 일요일의 해와 주의 해가 다를 수 있어 검색·조회에서 둘 다 본다 (v1.5.4). */
  function weekYearOfDate(dateStr) {
    const d = parseYmd(String(dateStr || ''));
    if (!d || isNaN(d.getTime())) return 0;
    return addDays(d, 4).getFullYear();
  }
  /** 그 날짜 기록이 그 해 검색에 들어가는가 — 날짜의 해, 또는 그 기록이 가진 주간 메모의 주(週) 해 */
  function dayInSearchYear(day, year) {
    const y = String((day && day.date) || '').slice(0, 4);
    if (y === String(year)) return true;
    const wm = day && day.weekMemo;
    if (!wm || typeof wm !== 'object') return false;
    const has = (String(wm.note || '').trim().length > 0) || ((wm.photos || []).length > 0);
    return has && String(weekYearOfDate(day.date)) === String(year);
  }
  function searchMonthLabel(month) {
    const ym = memoYearMonth(month);
    const nowYear = new Date().getFullYear();
    return (ym.year === nowYear ? '' : ym.year + '년 ') + ym.month + '월 메모';
  }

  /** 지금 검색 화면의 상태 — 점검용 (v1.5.4: NurungjiTest.search 가 늘 이 함수를 쓴다) */
  function searchSnapshot() {
    return {
      q: searchState.q, scope: searchState.scope, year: searchState.year,
      groups: $$('#searchResults .sr-group').length,
      rows: $$('#searchResults .sr-row').length,
      meta: $('#searchMeta') ? $('#searchMeta').textContent : '',
      yearOptions: $$('#searchYear option').map(o => o.value),
      yearValue: $('#searchYear') ? $('#searchYear').value : '',
      marks: $$('#searchResults .sr-text mark').length,
      first: $$('#searchResults .sr-row').slice(0, 4).map(r => r.textContent.replace(/\s+/g, ' ').trim()),
      kinds: $$('#searchResults .sr-row').map(r => r.dataset.kind)
    };
  }

  async function runSearch(explicit) {
    if (typeof explicit === 'string') {
      searchState.q = explicit;
      const si = $('#searchInput');
      if (si) si.value = explicit;
      syncSearchClear();
    }
    const seq = ++searchState.seq;
    const terms = searchTerms(searchState.q);
    const meta = $('#searchMeta'), host = $('#searchResults');
    if (!meta || !host) return;
    let days = [], memos = [];
    try {
      // 연도 경계를 알려면 전체를 한 번 읽어야 한다 — 목록이 작아(수백~수천 줄) 금방이다
      days = await getAllDays();
      memos = await getAllMemos();
      await fillSearchYears(days, memos);
    } catch (e) {
      meta.textContent = '기록을 읽지 못했습니다: ' + (e && e.message ? e.message : e);
      return;
    }
    if (seq !== searchState.seq) return;
    if (!terms.length) {
      host.innerHTML = '';
      meta.textContent = `${searchState.year || viewYear()}년 기록 ${days.filter(d => dayInSearchYear(d, searchState.year || viewYear())).length}일에서 찾습니다 · ` + SEARCH_META_DEFAULT;
      return;
    }
    meta.textContent = '찾는 중…';
    const year = String(searchState.year || viewYear());
    const inYear = s => String(s || '').slice(0, 4) === year;
    // v1.5.4 — 12월 마지막 주(일요일이 12월, 주의 목요일이 다음 해)처럼 연도가 걸친 주는
    //   양쪽 해 어느 쪽에서 찾아도 그 주의 주간 메모가 나오게 한다.
    const allDays = days.filter(d => dayInSearchYear(d, year));
    const allMemos = memos.filter(m => inYear(m.month));
    days = searchState.scope === 'memo' ? [] : allDays;
    memos = searchState.scope === 'day' ? [] : allMemos;

    const groups = [];
    days.forEach(day => {
      const hits = daySearchHits(day, terms);
      if (hits.length) groups.push({ type: 'day', date: day.date, month: '', key: day.date, hits: hits });
    });
    memos.forEach(rec => {
      const hits = memoSearchHits(rec, terms);
      if (hits.length) groups.push({ type: 'memo', date: '', month: rec.month, key: rec.month + '-31', hits: hits });
    });
    groups.sort((a, b) => (a.key < b.key ? 1 : (a.key > b.key ? -1 : 0)));

    let total = 0;
    groups.forEach(g => { total += g.hits.length; });
    if (!total) {
      host.innerHTML = `<div class="sr-empty">${year}년에는 ‘${esc(String(searchState.q).trim())}’ 와 맞는 기록이 없습니다.<br>` +
        `연도를 바꾸면 다른 해의 기록에서도 찾아봅니다.</div>`;
      meta.textContent = `${year}년 · 0곳 · 다른 낱말이나 다른 연도로 찾아보세요`;
      return;
    }
    const html = [];
    let rows = 0;
    for (const g of groups) {
      if (rows >= SEARCH_MAX_ROWS) break;
      const head = g.type === 'day' ? searchDayLabel(g.date) : searchMonthLabel(g.month);
      html.push(`<div class="sr-group"><button type="button" class="sr-head" data-type="${g.type}"` +
        ` data-date="${g.date}" data-month="${g.month}">${esc(head)}<span class="sr-go">›</span></button>`);
      for (const h of g.hits) {
        if (rows >= SEARCH_MAX_ROWS) break;
        rows++;
        html.push(`<button type="button" class="sr-row" data-type="${g.type}" data-date="${g.date}"` +
          ` data-month="${g.month}" data-kind="${h.kind}" data-sched="${esc(h.schedId)}"` +
          ` data-item="${esc(h.itemId || '')}">` +
          `<span class="sr-field f-${h.kind}">${esc(h.label)}</span>` +
          `<span class="sr-text">${h.snippet}</span></button>`);
      }
      html.push('</div>');
    }
    host.innerHTML = html.join('');
    meta.textContent = `${year}년 · ${total}곳에서 찾았습니다` +
      (total > rows ? ` · 최근 ${rows}곳만 보여 줍니다` : '') +
      ' · 누르면 그 날짜로 이동';
    $$('#searchResults .sr-row, #searchResults .sr-head').forEach(b => {
      b.addEventListener('click', () => { jumpFromSearch(b.dataset); });
    });
  }

  function syncSearchClear() {
    const c = $('#searchClear');
    if (!c) return;
    c.classList.toggle('hidden', !($('#searchInput') || {}).value);
  }
  function openSearch() {
    $('#searchModal').classList.remove('hidden');
    searchState.year = String(viewYear());     // 보던 화면의 해가 기본
    const inp = $('#searchInput');
    if (inp) {
      inp.value = searchState.q || '';
      syncSearchClear();
      setTimeout(() => { try { inp.focus(); } catch (e) { /* 무시 */ } }, 80);
    }
    runSearch();
  }
  function closeSearch() { $('#searchModal').classList.add('hidden'); }

  function flashEl(el) {
    if (!el) return;
    try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
    catch (e) { try { el.scrollIntoView(); } catch (e2) { /* 무시 */ } }
    el.classList.remove('sr-flash');
    void el.offsetWidth;              // 같은 칸을 다시 눌러도 애니메이션이 다시 돈다
    el.classList.add('sr-flash');
    setTimeout(() => el.classList.remove('sr-flash'), 2100);
  }
  const DAY_FIELD_SEL = {
    sched: '#scheduleList', todo: '#scheduleList', memo: '#memoInput', journal: '#journalList',
    meal: '#mealList', shift: '#shiftRow', weather: '#weatherRow', temp: '#tempInput',
    ev: '#evCharge', med: '#medOnce', mednote: '#medNote', mood: '#moodRow', accnote: '#accNote'
  };
  async function jumpFromSearch(ds) {
    if (!ds) return;
    closeSearch();
    if (ds.type === 'memo' && ds.month) {
      state.memoMonth = ds.month;
      state.memo.sel = null;
      await setView('memo', { silent: state.view === 'memo' });
      if (ds.item) {
        const el = $('#memoCanvas .mm-item[data-id="' + ds.item + '"]');
        flashEl(el);
      } else {
        flashEl($('#memoLineInput'));
      }
      return;
    }
    if (!ds.date) return;
    // v1.5.4 — 주간 메모에서 찾은 글은 그 주 종이(주간 다이어리)로 넘어가 MEMO 칸을 짚어 준다
    if (ds.kind === 'weekmemo') {
      state.weekStart = weekStartOfDate(parseYmd(ds.date));
      state.weekMode = 'diary';
      state.diaryPage = 'week';
      paintWeekMode();
      await setView('week', { silent: true });
      await new Promise(r => setTimeout(r, 350));
      flashEl($('#wdPage .wd-wm-input'));
      return;
    }
    await openDay(ds.date);
    let el = null;
    if (ds.sched && ds.kind !== 'memo') {
      el = $('#scheduleList .sch-item[data-id="' + ds.sched + '"]');
    }
    if (!el && ds.kind === 'journal' && ds.item) {
      el = $('#journalList .jn-item[data-id="' + ds.item + '"]');
    }
    if (!el && DAY_FIELD_SEL[ds.kind]) el = $(DAY_FIELD_SEL[ds.kind]);
    flashEl(el);
  }

  /* ---------------- PDF 저장 ---------------- */
  function currentDocTitle() {
    if (state.view === 'week') return '누룽지 다이어리 ' + weekTitleOf(state.weekStart);
    if (state.view === 'memo') {
      const ym = memoYearMonth(state.memoMonth);
      return `누룽지 다이어리 ${ym.year}년 ${ym.month}월 메모`;
    }
    const d = parseYmd(state.day);
    return `누룽지 다이어리 ${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }
  /* PDF 안의 사진 화질 (v1.3.9)
     예전에는 PDF·현재 화면 모두 목록용 썸네일(긴 변 240px)을 그대로 썼다.
     1080×2340 캡처가 PDF 에 111×240 으로 들어가, 종이를 키울수록 더 흐려졌다(사용자 제보).
     이제 PDF 를 만들 때 저장된 원본에서 다시 뽑아 넣는다. */
  const PDF_SCREEN_PHOTO_MAX = 2000;   // 현재 화면 PDF — 화면 속 사진을 이 크기로 바꿔 인쇄
  const PDF_MONTH_PHOTO_MAX = 2000;    // 한 달 PDF
  const PDF_YEAR_PHOTO_MAX = 1400;     // 1년 PDF — 사진이 많아도 폰 메모리가 버티게

  /** PDF 에 넣을 사진 — 저장된 원본을 긴 변 maxSide 로 줄인 JPEG (이미 그보다 작으면 원본 그대로)
      원본을 읽지 못하는 사진(기기에서 사진 파일이 사라진 경우 등)은 목록용 썸네일로라도 넣는다. */
  async function pdfPhotoBlob(rec, maxSide) {
    if (!rec) return null;
    const srcBlob = rec.blob || rec.thumb;
    if (!srcBlob) return null;
    if (!maxSide) return srcBlob;
    let loaded;
    try { loaded = await loadImage(srcBlob); } catch (e) { return rec.thumb || srcBlob; }
    const { img, url } = loaded;
    try {
      const nw = img.naturalWidth || img.width || 0, nh = img.naturalHeight || img.height || 0;
      if (!nw || !nh) return rec.thumb || srcBlob;            // 깨진 사진 — 흐리더라도 썸네일
      if (Math.max(nw, nh) <= maxSide) return srcBlob;
      const c = document.createElement('canvas');
      drawTo(c, img, maxSide);
      const made = await canvasBlob(c, PHOTO_QUALITY);
      c.width = 0; c.height = 0;
      return made || srcBlob;
    } finally {
      try { img.src = ''; } catch (e) { /* 무시 */ }
      URL.revokeObjectURL(url);
    }
  }

  /* 현재 화면 PDF — 화면 속 사진(목록용 썸네일)을 인쇄하는 동안만 선명한 사진으로 바꿔 둔다.
     인쇄 창은 화면이 열린 뒤 한참 뒤에 찍히므로, afterprint 또는 10분 뒤에 원래대로 되돌린다. */
  let screenPdfUrls = [];
  let screenPdfRestore = [];
  let screenPdfTimer = null;
  function restoreScreenPdfPhotos() {
    if (screenPdfTimer) { clearTimeout(screenPdfTimer); screenPdfTimer = null; }
    const items = screenPdfRestore;
    screenPdfRestore = [];
    for (const item of items) {
      try {
        if (!item.img || !item.img.isConnected) continue;      // 화면이 다시 그려졌으면 그만
        // 예전 주소는 그 사이 화면이 다시 그려질 때 revoke 됐을 수 있다 — 그때는 새로 받아 온다
        // (v1.3.12 — 인쇄 뒤에는 주간 종이와 같이 선명한 사본으로 돌린다. 썸네일로 되돌리지 않는다)
        if (item.pid) {
          photoUrl(item.pid, item.kind || 'screen').then(u => { if (u && item.img.isConnected) item.img.src = u; })
            .catch(() => { try { item.img.src = item.prevSrc; } catch (e) { /* 무시 */ } });
        } else {
          item.img.src = item.prevSrc;
        }
      } catch (e) { /* 무시 */ }
    }
    const urls = screenPdfUrls;
    screenPdfUrls = [];
    // 지금 화면이 아직 쓰는 사진 주소는 남기고, 아무도 안 쓰는 것만 정리한다
    setTimeout(() => {
      const live = new Set(Array.from(document.querySelectorAll('img')).map(i => i.src));
      urls.forEach(u => { if (!live.has(u)) { try { URL.revokeObjectURL(u); } catch (e) { /* 무시 */ } } });
    }, 1500);
  }
  window.addEventListener('afterprint', () => {
    if (screenPdfRestore.length || screenPdfUrls.length) restoreScreenPdfPhotos();
  });

  /** 지금 보고 있는 화면의 사진만 — 숨은 보기(주·일간·메모)의 사진까지 2000px 로 만들지 않는다 */
  function screenPdfScopeSel() {
    if (state.view === 'day') return '#dayView img';
    if (state.view === 'week') return state.weekMode === 'list' ? '#weekView img' : '#weekDiary img';
    if (state.view === 'memo') return '#memoView img';
    return '';
  }

  async function upgradeScreenPhotosForPdf(maxSide) {
    restoreScreenPdfPhotos();
    const sel = screenPdfScopeSel();
    if (!sel) return;
    const imgs = Array.from(document.querySelectorAll(sel));
    const tasks = imgs.map(async img => {
      const holder = img.closest('[data-pid]');
      const pid = img.dataset.pid || (holder && holder.dataset.pid);
      if (!pid) return;
      const rec = await getPhoto(pid);
      const blob = await pdfPhotoBlob(rec, maxSide);
      if (!blob) return;
      const u = URL.createObjectURL(blob);
      screenPdfUrls.push(u);
      screenPdfRestore.push({ img, prevSrc: img.src, pid,
        kind: (img.closest && img.closest('#wdPage')) ? 'screen' : 'thumb' });
      img.src = u;
      if (typeof img.decode === 'function') {
        try { await img.decode(); } catch (e) { /* 무시 */ }
      }
    });
    await Promise.all(tasks);
  }

  /* 인쇄 직전 준비 (v1.5.9)
     — 안드로이드 WebView 는 인쇄 창을 연 순간의 화면을 찍는다. 사진(blob) 디코딩이나
       글꼴·레이아웃이 끝나기 전에 열면 빈 장·회색 장이 나오거나 아예 출력되지 않았다.
     — 사진 decode() · 글꼴 · 두 번의 프레임을 기다린 뒤 장수를 확인해 돌려준다. */
  async function awaitPrintReady(root) {
    const host = root || $('#yearPrint');
    const imgs = host ? Array.from(host.querySelectorAll('img')) : [];
    await Promise.all(imgs.map(img => {
      if (typeof img.decode !== 'function') return Promise.resolve();
      if (img.complete && img.naturalWidth > 0) return Promise.resolve();
      return img.decode().catch(() => { /* 깨진 사진은 그대로 둔다 */ });
    }));
    try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch (e) { /* 무시 */ }
    await new Promise(r => { if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => requestAnimationFrame(r)); else setTimeout(r, 60); });
    const pages = host ? host.children.length : 0;
    const undecoded = imgs.filter(i => i.naturalWidth === 0).length;
    return { pages, images: imgs.length, undecoded };
  }

  async function savePdf() {    // 1년 PDF를 만든 직후라면 그 인쇄용 페이지를 먼저 치운다(현재 화면이 가려지지 않게)
    if (document.body.classList.contains('year-mode')) clearYearPrint();
    // 주간 다이어리 화면이면 그 주간 장 한 장만 A4 가로로 (v1.3.9)
    if (state.view === 'week' && state.weekMode === 'diary' && state.diaryPage === 'week') {
      return saveWeekPdfHere();
    }
    const title = currentDocTitle();
    try { await upgradeScreenPhotosForPdf(PDF_SCREEN_PHOTO_MAX); } catch (e) { /* 실패하면 화면 그대로 인쇄 */ }
    if (hasBridge && typeof Bridge.saveAsPdf === 'function') {
      try {
        Bridge.saveAsPdf(title);
        toast('PDF로 저장 창을 엽니다', 2500);
        screenPdfTimer = setTimeout(restoreScreenPdfPhotos, 600000);
      } catch (e) {
        restoreScreenPdfPhotos();
        toast('PDF 저장 실패: ' + e.message, 3500);
      }
      return;
    }
    toast('인쇄 창에서 “PDF로 저장”을 고르세요', 2600);
    setTimeout(() => {
      window.print();
      screenPdfTimer = setTimeout(restoreScreenPdfPhotos, 600000);
    }, 350);
  }

  /* 주간 화면의 `현재 화면 PDF` — 그 주간 장 하나를 A4 가로 한 장으로 깔끔하게 (v1.3.9)
     화면을 그대로 찍으면 A4 세로라 오른쪽 날짜 칸이 잘리고 화면 버튼·월 메모가 같이 찍혔다.
     백업 PDF(한 달·1년)의 주간 장과 같은 종이를 한 장만 만들어 그 장만 인쇄한다. */
  async function buildWeekPrintHere() {
    const host = $('#yearPrint');
    if (!host) throw new Error('인쇄 영역을 찾지 못했습니다');
    const start = weekFirstDay(state.weekStart);           // 일요일
    const wk = diaryWeekOf(start);
    clearYearPrint();
    document.body.classList.add('year-mode');
    host.classList.remove('hidden');
    const prevStyle = host.getAttribute('style') || '';
    host.style.cssText = 'display:block;position:absolute;left:-20000px;top:0;width:auto;';
    // 말일 칸의 ⚡ 충전 월 합계를 위해 그 달 1일부터 그 주 끝까지 읽는다
    const from = new Date(start.getFullYear(), start.getMonth(), 1);
    const days = await getDaysRange(ymd(from), ymd(addDays(start, 7)));
    const dates = [];
    for (let i = 0; i < 7; i++) dates.push(ymd(addDays(start, i)));
    const prevMap = await prevTotalsFor(dates);
    const page = await buildYearWeekPage(wk.year, wk, days, prevMap, PDF_SCREEN_PHOTO_MAX);
    host.appendChild(page);
    fitAccCards(page);                    // 칸 폭에 맞춰 3칸 카드 글자를 줄인다 (v1.3.11)
    syncPhotoHeights(page);
    paintDrawCanvases(page);              // ✍️ 손글씨를 종이 칸에 그린다 (v1.5.7)
    watchPhotoLayers(page);
    const rule = $('#pageRule');
    if (rule) rule.textContent = '@page{size:A4 landscape;margin:7mm}';   // 가로 한 장
    host.setAttribute('style', prevStyle);
    return { pages: 1, week: wk.no, start: ymd(wk.start), end: ymd(wk.end) };
  }

  async function saveWeekPdfHere() {
    const title = currentDocTitle();
    busy(true, '이번 주 다이어리를 A4 가로 한 장으로 만드는 중…');
    try {
      const r = await buildWeekPrintHere();
      const ready = await awaitPrintReady();          // 사진 디코딩·글꼴·레이아웃을 끝낸 뒤 인쇄 (v1.5.9)
      if (!ready.pages) throw new Error('인쇄할 주간 장을 만들지 못했습니다');
      if (hasBridge && typeof Bridge.saveAsPdfLandscape === 'function') {
        Bridge.saveAsPdfLandscape(title);
      } else if (hasBridge && typeof Bridge.saveAsPdf === 'function') {
        Bridge.saveAsPdf(title);
      } else {
        toast('A4 가로 한 장 · 인쇄 창에서 ‘PDF로 저장’을 고르세요', 3200);
        setTimeout(() => window.print(), 400);
      }
      toast(`${r.start} ~ ${r.end} 주간 · A4 가로 한 장 · PDF로 저장 창을 엽니다`, 3400);
      setTimeout(clearYearPrint, 600000);
      return r;
    } catch (e) {
      clearYearPrint();
      toast('주간 PDF를 만들지 못했습니다: ' + e.message, 4200);
      return null;
    } finally { busy(false); }
  }

  /* ---------------- 1년 다이어리 PDF (월 12장 + 주 52/53장, 가로 A4) ----------------
     굿노트에 올려 쓰는 종이 다이어리처럼, 한 해 전체를 가로형 A4 벡터 텍스트로 찍는다.
     화면 조작 요소는 인쇄에서 숨기고 #yearPrint 안의 페이지만 인쇄한다.
     한 달 PDF 는 사진을 긴 변 2000px, 1년 PDF 는 메모리를 고려해 1400px 까지 원본에서 다시 뽑아 쓴다 (v1.3.9). */
  const MONTH_EN = ['JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE',
    'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER'];
  const WD_EN = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  let yearObjUrls = [];
  function clearYearPrint() {
    yearObjUrls.forEach(u => { try { URL.revokeObjectURL(u); } catch (e) { /* 무시 */ } });
    yearObjUrls = [];
    const host = $('#yearPrint');
    if (host) { host.innerHTML = ''; host.removeAttribute('style'); }
    document.body.classList.remove('year-mode');
    const rule = $('#pageRule');
    if (rule) rule.textContent = '';
  }
  async function yearPhotoUrl(id, maxSide) {
    const rec = await getPhoto(id);
    const blob = await pdfPhotoBlob(rec, maxSide);
    if (!blob) return '';
    const u = URL.createObjectURL(blob);
    yearObjUrls.push(u);
    return u;
  }
  /** 월별 메모 사진 — 영수증 글자가 읽히도록 저장된 원본(긴 변 1080px)을 그대로 쒴다 */
  function yearMemoPhotoUrl(id) {
    return getPhoto(id).then(rec => {
      if (!rec) return '';
      const u = URL.createObjectURL(rec.blob || rec.thumb);
      yearObjUrls.push(u);
      return u;
    });
  }
  function mmd(d) { return `${d.getMonth() + 1}.${pad(d.getDate())}`; }
  /** 1년을 정확히 52장으로 — 12월 31일까지 들어오도록 일요일 시작 주를 맞춘다.
      (1월 1일이 주 중간이면 그 앞 며칠은 1월 달력 페이지에 자세히 들어간다) */
  function weeksOfYear(year) {
    const jan1 = new Date(year, 0, 1);
    const dec31 = new Date(year, 11, 31);
    let start = addDays(jan1, -jan1.getDay());
    while (addDays(start, 51 * 7 + 6) < dec31) start = addDays(start, 7);
    const out = [];
    for (let i = 0; i < 52; i++) {
      const s = addDays(start, i * 7);
      out.push({ no: i + 1, start: s, end: addDays(s, 6) });
    }
    return out;
  }
  /** 그 주를 대표하는 달 — 목요일이 속한 달 (굿노트 주간 페이지처럼 달마다 색인을 맞춘다) */
  function weekMonthOf(start) { return addDays(start, 4).getMonth() + 1; }
  function yearTabs(activeMonth, memoPage) {
    let s = '<div class="yp-tabs">';
    for (let m = 1; m <= 12; m++) s += `<span class="yp-tab${m === activeMonth && !memoPage ? ' on' : ''}">${m}</span>`;
    s += `<span class="yp-tab memo${memoPage ? ' on' : ''}">memo</span></div>`;
    return s;
  }
  function yearHead(day, evSum) {
    if (!day) return '';
    const sh = dayFieldsOn('shift') && day.shift && SHIFTS[day.shift]
      ? `<span class="yw-sh ${SHIFTS[day.shift].cls}">${SHIFTS[day.shift].short}</span>` : '';
    const we = dayFieldsOn('weather') ? WEATHERS.find(w => w.k === day.weather) : null;
    const mo = dayFieldsOn('mood') ? moodEmojis(day, 3) : '';
    const med = dayFieldsOn('meds') && day.meds && day.meds.done ? `<span class="yw-med" title="약 복용">💊</span>` : '';
    return sh + (we ? `<span class="yw-w">${we.e}</span>` : '') +
      (mo ? `<span class="yw-mood" title="${esc(moodTitle(day))}">${mo}</span>` : '') +
      med + (dayFieldsOn('ev') ? evHeadBadge(day, 'yw', evSum) : '');
  }
  function shortWon(n) {
    const v = Math.round(Number(n) || 0);
    return fmtNum(v);
  }

  /** 금액을 억/만 단위로 짧게 — 48,300,000 → 4,830만 */
  function compactWon(n) {
    const v = Math.round(Math.abs(Number(n) || 0));
    if (!v) return '0';
    const eok = Math.floor(v / 100000000);
    const man = Math.round((v % 100000000) / 10000);
    if (eok && man) return `${eok}억 ${fmtNum(man)}만`;
    if (eok) return `${eok}억`;
    return `${fmtNum(man)}만`;
  }
  /** 계좌는 3칸 카드 — 코스피 | 🏦 퇴직연금 | 💼 ISA (v1.3.11)
      일간 화면의 카드와 같은 모양(위 큰 수치 · 아래 전일 대비·수익률, 셋째 칸 짙은 남색)을
      주간 날짜 칸과 주간·한 달·1년 PDF 에도 그린다. 칸이 좁아 글자 크기는 그린 뒤
      fitAccCards() 가 칸 폭에 맞춰 줄인다. */
  function accountOneLine(day, prev, cls) {
    const total = accountTotal(day);
    if (total === null) return '';
    const acc = day.account || {};
    const p = amountNum(acc.pension);
    const i = amountNum(acc.isa);
    const prevDay = (prev && typeof prev === 'object') ? prev : null;
    const prevTotal = prevDay ? accountTotal(prevDay) : prev;
    const prevAcc = (prevDay && prevDay.account) || null;
    const kp = acc.index && acc.index.kospi;
    const hasIdx = !!(kp && Number(kp.value));
    // 옛 기록 — 두 계좌 칸도 지수도 없이 총액만 있으면 예전처럼 한 칸으로 넓게 (호환)
    if (p === null && i === null && !hasIdx) {
      const went = (prevTotal === null || prevTotal === undefined) ? 'flat'
        : (total > prevTotal ? 'up' : (total < prevTotal ? 'down' : 'flat'));
      return `<div class="${cls || 'yw-acc-line'} acc3 one">` +
        `<span class="acc3-c tot ${went}">💰 총 ${compactWon(total)}</span></div>`;
    }
    // 코스피 — 지수는 ‘지수’ 그대로, 등락률까지 (상승 빨강 · 하락 파랑)
    const idxSub = hasIdx
      ? (() => {
          const diff = Number(kp.diff) || 0, pct = Number(kp.pct) || 0;
          return {
            cls: diff > 0 ? 'up' : (diff < 0 ? 'down' : 'flat'),
            text: `${diff > 0 ? '▲ +' : (diff < 0 ? '▼ -' : '')}${fmtNum(Math.abs(diff), 2)}` +
              ` (${pct > 0 ? '+' : (pct < 0 ? '-' : '')}${fmtNum(Math.abs(pct), 2)}%)`
          };
        })()
      : { cls: 'flat', text: '지수 없음' };
    const pp = prevAcc ? amountNum(prevAcc.pension) : null;
    const pi = prevAcc ? amountNum(prevAcc.isa) : null;
    const cell = (k, vTxt, unit, sub, dark, empty) =>
      `<div class="accq-c${dark ? ' dark' : ''}${empty ? ' empty' : ''}">` +
      `<div class="accq-k">${k}</div>` +
      `<div class="accq-v">${vTxt}${(unit && !empty) ? '<span class="u">원</span>' : ''}</div>` +
      `<div class="accq-s ${sub.cls}">${esc(sub.text)}</div></div>`;
    return `<div class="${cls || 'yw-acc-line'} accq" aria-label="코스피 · 퇴직연금 · ISA">` +
      cell('코스피', hasIdx ? fmtNum(kp.value, 2) : '—', false, idxSub, false, !hasIdx) +
      cell('🏦 퇴직연금', p === null ? '—' : fmtThousands(String(Math.round(p))), true,
        accSubOf(p, pp, '기록 없음', { compact: true }), false, p === null) +
      cell('💼 ISA', i === null ? '—' : fmtThousands(String(Math.round(i))), true,
        accSubOf(i, pi, '기록 없음', { compact: true }), true, i === null) +
      `</div>`;
  }
  /* 좁은 날짜 칸의 3칸 카드 — 세 칸이 같은 글자 크기를 쓰도록 가장 좁게 맞는 크기를 정한다.
     주간 종이 보기와 PDF(1년·한 달·주간)가 같은 함수를 써서 결과가 1px 안에서 같다. */
  const ACCQ_V_MAX = 10.8, ACCQ_V_MIN = 3.8;
  const ACCQ_S_MAX = 6.9, ACCQ_S_MIN = 3.2;
  /** 두 손가락으로 벌리는 동안 매 프레임 재지 않게 — 손을 떼고 잠시 뒤 한 번만 맞춘다 */
  let accFitTimer = 0;
  function scheduleAccFit(root) {
    if (accFitTimer) clearTimeout(accFitTimer);
    accFitTimer = setTimeout(() => { accFitTimer = 0; fitAccCards(root); }, 90);
  }
  function fitAccCards(root) {
    const groups = Array.from((root || document).querySelectorAll('.accq'))
      .filter(g => g.clientWidth > 0);          // 아직 화면에 안 놓인 장은 건너뛴다
    groups.forEach(g => {
      const cells = Array.from(g.querySelectorAll('.accq-c'));
      if (!cells.length) return;
      const fit = (sel, maxPx, minPx) => {
        const els = cells.map(c => c.querySelector(sel)).filter(Boolean);
        if (!els.length) return;
        const over = () => els.some(el => el.scrollWidth > el.clientWidth);
        els.forEach(el => { el.style.fontSize = maxPx + 'px'; });
        let lo = minPx, hi = maxPx;
        for (let n = 0; n < 12 && hi - lo > 0.1; n++) {
          const mid = (lo + hi) / 2;
          els.forEach(el => { el.style.fontSize = mid + 'px'; });
          if (over()) hi = mid; else lo = mid;
        }
        let size = Math.max(minPx, Math.floor(lo * 10) / 10);
        // 칸 폭은 소수점에서 반올림되므로, 막 끝에 걸린 칸이 1px 넘칠 수 있다 — 넘치지 않을 때까지 조금씩 줄인다
        for (let guard = 0; guard < 40; guard++) {
          els.forEach(el => { el.style.fontSize = size + 'px'; });
          if (!over() || size <= minPx) break;
          size = Math.max(minPx, +(size - 0.2).toFixed(1));
        }
        els.forEach(el => { el.style.fontSize = size + 'px'; });
      };
      fit('.accq-v', ACCQ_V_MAX, ACCQ_V_MIN);
      fit('.accq-s', ACCQ_S_MAX, ACCQ_S_MIN);
    });
  }
  /** 날짜칸 안쪽 — 입력한 것만, 짧게. (전날 대비를 위해 prevTotal 을 받는다)
      opts.prefix 로 클래스 앞머리를 바꿔 PDF(yw-)와 앱 안 다이어리(wd-)에 같이 쓴다. */
  function dayCellInner(day, prevTotal, opts) {
    opts = opts || {};
    const P = opts.prefix || 'yw';
    let out = '';
    if (dayFieldsOn('schedule')) {
      const list = (day.schedules || []).slice().sort((a, b) => (a.time || '').localeCompare(b.time || ''));
      for (const s of list) {
        out += `<div class="${P}-line">${s.time ? `<b>${esc(s.time)}</b> ` : ''}${esc(s.title)}${s.done ? ' <span class="${P}-done">✓</span>' : ''}</div>`;
      }
    }
    // 📔 일일일지 (v1.5.9) — 시간 + 제목(없으면 내용 첫 줄)
    if (dayFieldsOn('journal')) {
      for (const j of journalOf(day)) {
        const t = journalLineText(j);
        if (!t) continue;
        out += `<div class="${P}-jn">${j.time ? `<i>${esc(j.time)}</i> ` : ''}${esc(t)}</div>`;
      }
    }
    if (dayFieldsOn('meals')) {
      const meals = [['점심', day.meals.lunch], ['저녁', day.meals.dinner]]
        .filter(([, v]) => v).map(([l, v]) => `${l} ${esc(v)}`);
      if (meals.length) out += `<div class="${P}-meal">${meals.join(' · ')}</div>`;
    }
    if (dayFieldsOn('meds') && day.meds.note) out += `<div class="${P}-note">${esc(day.meds.note)}</div>`;
    const memo = (day.memo || '').trim();
    if (dayFieldsOn('memo') && memo) out += `<div class="${P}-memo">${esc(opts.short ? memo.split('\n')[0].slice(0, 44) : memo)}</div>`;
    if (!opts.skipAccount && dayFieldsOn('account')) out += accountOneLine(day, prevTotal);
    return out;
  }

  /** 월별 메모 1장 — 그 달 캔버스에 놓은 사진·글상자를 놓은 자리 그대로 가로 A4에 찍는다.
      아무것도 놓지 않은 달도 ‘○월 메모 (비어 있음)’ 한 장으로 자리를 지켜 12장을 꼭 맞춘다. */
  async function buildYearMemoPage(year, month, memoRec, legacyRec) {
    const page = document.createElement('div');
    page.className = 'year-page yp-memo';
    page.dataset.page = `memo-${pad(month)}`;
    const rec = memoRec ? normalizeMemo(memoRec, `${year}-${pad(month)}`) : { month: '', items: [], note: '' };
    const items = rec.items.slice().sort((a, b) => (a.z || 1) - (b.z || 1));
    const blocks = [];
    for (const it of items) {
      const geom = `left:${it.x.toFixed(2)}%;top:${it.y.toFixed(2)}%;width:${it.w.toFixed(2)}%;height:${it.h.toFixed(2)}%;z-index:${it.z || 1}`;
      if (it.type === 'photo') {
        const u = await yearMemoPhotoUrl(it.photoId);
        if (u) blocks.push(`<img class="yq-item yq-photo" src="${u}" alt="" style="${geom}">`);
      } else {
        blocks.push(`<div class="yq-item yq-note" style="${geom}">${esc(it.text || '')}</div>`);
      }
    }
    const photos = items.filter(i => i.type === 'photo').length;
    const stage = blocks.length
      ? blocks.join('')
      : `<div class="yq-empty"><b>${month}월 메모</b><span>(비어 있음)</span></div>`;
    const legacyItems = ((legacyRec && legacyRec.items) || []).filter(it => it.amount || it.memo);
    const legacy = legacyItems.length
      ? `<div class="yq-legacy">` + legacyItems.map(it =>
        `<b>${esc(it.title)}</b> ${esc(it.amount || '')}${it.memo ? ' ' + esc(it.memo) : ''}`).join(' · ') + `</div>`
      : '';
    page.innerHTML = `
      ${yearTabs(month, true)}
      <div class="yp-head">
        <span class="yp-brand">${year} 누룽지 다이어리</span>
        <span class="yp-title"><b>${month}</b>월 <em>MEMO</em></span>
        <span class="yp-sub">${rec.note ? esc(rec.note) : (photos ? `사진 ${photos}장` : '자유 배치 메모')}</span>
      </div>
      ${legacy}
      <div class="yq-wrap"><div class="yq-stage">${stage}</div></div>`;
    return page;
  }

  /** 주간 1장 — 왼쪽 위 MEMO + 일~토 7칸 (4열 × 2행) */
  async function buildYearWeekPage(year, week, days, prevMap, photoMaxSide) {
    const page = document.createElement('div');
    page.className = 'year-page yp-week';
    page.dataset.page = `week-${pad(week.no)}`;
    const mon = weekMonthOf(week.start);
    const cells = [];
    for (let i = 0; i < 7; i++) {
      const d = addDays(week.start, i);
      const ds = ymd(d);
      const day = days[ds] || emptyDay(ds);
      const isOut = d.getFullYear() !== year;
      const wd = d.getDay();
      // 앱에서 맞춰 둔 사진 자리·크기를 그대로 (같은 백분율 좌표)
      const photos = dayFieldsOn('photos') ? await photoLayerHtml(day, 'yw', id => yearPhotoUrl(id, photoMaxSide)) : '';
      // ✍️ 손글씨 (v1.5.7) — PDF 장도 같은 canvas (칸 위에 그대로 인쇄된다)
      const drawCv = (dayFieldsOn('draw') && drawHasInk(day.draw)) ? (drawMap.set('d:' + ds, day.draw), drawCanvasHtml('yw', 'd:' + ds)) : '';
      // 말일 칸에는 그 달 ⚡ 전기차 충전 합계를 머리줄에 함께 적는다
      const evSum = isMonthEnd(ds) ? evSumOf(days, d.getFullYear(), d.getMonth() + 1) : null;
      cells.push(`<div class="yw-cell yw-day${isOut ? ' out' : ''}" data-date="${ds}">
          <div class="yw-dhead">
            <span class="yw-ddate">${mmd(d)}</span>
            <span class="yw-dwd${wd === 0 ? ' sun' : (wd === 6 ? ' sat' : '')}">${WD_EN[wd]}</span>
            ${yearHead(day, evSum)}
          </div>
          <div class="yw-dbody yw-ruled${cellDensityClass(day)}">
            <div class="yw-darea">
              <div class="yw-dinner">
                ${dayCellInner(day, prevMap[ds], { skipAccount: true })}
              </div>
            </div>
            ${dayFieldsOn('account') ? accountOneLine(day, prevMap[ds], 'yw-acc-line') : ''}
            ${photos}
            ${drawCv}
          </div>
        </div>`);
    }
    page.innerHTML = `
      ${yearTabs(mon)}
      <div class="yw-head">
        <span class="yw-mnum">${mon}</span>
        <span class="yw-name">WEEKLY</span>
        <span class="yw-year">${year}</span>
        <span class="yw-range">${mmd(week.start)} – ${mmd(week.end)} · ${week.no}번째 주</span>
      </div>
      <div class="yw-grid">
        ${await weekMemoCellHtml(week, days, 'yw', id => yearPhotoUrl(id, photoMaxSide))}
        ${cells[0]}${cells[1]}${cells[2]}
        ${cells[3]}${cells[4]}${cells[5]}${cells[6]}
      </div>`;
    return page;
  }

  /** 1년치 인쇄용 페이지를 만든다. 만들어진 장수를 돌려준다.
      순서는 실제 다이어리처럼 달마다 그 달의 주간 장들이 먼저 나오고,
      그 달을 결산하는 ‘○월 메모’ 장이 마지막 장으로 붙는다
      (1월 주간 → 1월 메모 → 2월 주간 → 2월 메모 → … → 12월 주간 → 12월 메모). */
  async function buildYearPrint(year, opts) {
    opts = opts || {};
    const host = $('#yearPrint');
    if (!host) throw new Error('인쇄 영역을 찾지 못했습니다');
    const month = Number(opts.month) || 0;            // 0 이면 1년 전체, 1~12 면 그 달만
    clearYearPrint();
    document.body.classList.add('year-mode');
    host.classList.remove('hidden');
    // 인쇄용 장은 화면에서 숨겨져 있어(getBoundingClientRect = 0) 사진 자리를 잴 수 없다.
    // 만드는 동안만 화면 밖에 펼쳐 두어 실제 칸 크기를 재고, 끝나면 원래대로 돌린다 (v1.3.2)
    const prevStyle = host.getAttribute('style') || '';
    host.style.cssText = 'display:block;position:absolute;left:-20000px;top:0;width:auto;';
    // 한 달만 찍을 때도 그 달 주간 장이 앞뒤 달로 걸치므로 일주일씩 넉넉히 읽는다
    const days = month
      ? await getDaysRange(ymd(addDays(new Date(year, month - 1, 1), -7)),
                           ymd(addDays(new Date(year, month, 0), 7)))
      // v1.5.4 — 52번째 주가 다음 해 1월로 걸치면 그 1월 날들의 기록·사진도 찍히게 뒤로 7일 더 읽는다.
      : await getDaysRange(ymd(addDays(new Date(year, 0, 1), -7)), ymd(addDays(new Date(year, 11, 31), 7)));
    const legacyRecs = {};
    (await getAllMonths()).forEach(m => { legacyRecs[m.month] = m; });
    // 전날 대비를 한 줄에 넣기 위해 날짜별 직전 계좌 합계를 미리 계산해 둔다
    const prevMap = {};
    {
      const keys = Object.keys(days).filter(k => accountTotal(days[k]) !== null).sort();
      let last = null;
      for (const k of keys) { prevMap[k] = last; last = days[k]; }
    }
    const weeks = weeksOfYear(year);
    const weeksByMonth = {};
    weeks.forEach(w => {
      const m = weekMonthOf(w.start);
      (weeksByMonth[m] = weeksByMonth[m] || []).push(w);
    });
    // 한 달 PDF 는 2000px, 1년 PDF 는 1400px — 64장을 한 번에 만들어도 메모리가 버티게
    const photoMaxSide = month ? PDF_MONTH_PHOTO_MAX : PDF_YEAR_PHOTO_MAX;
    const months = month ? [month] : Array.from({ length: 12 }, (_, i) => i + 1);
    const order = [];
    let weekCount = 0;
    for (const m of months) {
      // 그 달의 주간 장들을 먼저 놓고, 맨 마지막 장에 그 달을 결산하는 ‘○월 메모’를 둔다
      for (const w of (weeksByMonth[m] || [])) {
        const page = await buildYearWeekPage(year, w, days, prevMap, photoMaxSide);
        host.appendChild(page);
        fitAccCards(page);               // 칸 폭에 맞춰 3칸 카드 글자를 줄인다 (v1.3.11)
        syncPhotoHeights(page);          // 사진을 사진 비율에 맞춰 칸 안에 다시 앉힌다
        paintDrawCanvases(page);         // ✍️ 손글씨도 칸에 그린다 (v1.5.7)
        watchPhotoLayers(page);
        order.push(`week-${pad(w.no)}`);
        weekCount++;
      }
      const key = `${year}-${pad(m)}`;
      const memoRec = await getMemo(key);          // 없으면 예전 보관함 사진에서 한 번 옮긴다
      host.appendChild(await buildYearMemoPage(year, m, memoRec, legacyRecs[key]));
      order.push(`memo-${pad(m)}`);
    }
    const rule = $('#pageRule');
    if (rule) rule.textContent = '@page{size:A4 landscape;margin:7mm}';  // 가로 인쇄
    host.setAttribute('style', prevStyle);          // 화면 밖 임시 배치를 되돌린다
    return {
      months: months.length, weeks: weekCount, pages: host.children.length,
      order: order, month: month || null
    };
  }

  /** 그 달만 — 주간 장 + ○월 메모 한 장 */
  function buildMonthPrint(year, month) {
    return buildYearPrint(year, { month: Number(month) });
  }

  function setYearPdfNote(year) {
    const note = $('#pdfYearNote');
    if (!note) return;
    const weeks = weeksOfYear(year);
    note.textContent = `${year}년은 주 ${weeks.length}장 + 월별 메모 12장 = ${12 + weeks.length}장입니다 · 가로 A4 · ` +
      `달마다 그 달 주간 장들이 끝난 뒤 마지막 장에 ‘○월 메모’ 결산이 들어갑니다 · 확대해도 글자가 깨지지 않는 벡터 텍스트`;
  }

  async function printYearDiary(year) {
    year = Number(year) || new Date().getFullYear();
    busy(true, `${year}년 다이어리 PDF를 만드는 중…`);
    try {
      closeSettings();
      const r = await buildYearPrint(year);
      busy(true, `${r.pages}장을 인쇄 창으로 넘기는 중…`);
      const ready = await awaitPrintReady();           // 사진 디코딩·글꼴·레이아웃 끝낸 뒤 인쇄 (v1.5.9)
      if (!ready.pages) throw new Error('인쇄할 장을 만들지 못했습니다 (기록이 비어 있는지 확인해 주세요)');
      const title = `${year}년 누룽지 다이어리 (${r.pages}장)`;
      if (hasBridge && typeof Bridge.saveAsPdfLandscape === 'function') {
        Bridge.saveAsPdfLandscape(title);
      } else if (hasBridge && typeof Bridge.saveAsPdf === 'function') {
        Bridge.saveAsPdf(title);
      } else {
        toast(`${r.pages}장 · 인쇄 창에서 ‘PDF로 저장’을 고르세요`, 3200);
        setTimeout(() => window.print(), 400);
      }
      toast(`${r.pages}장 다이어리 · PDF로 저장 창을 엽니다`, 3400);
      // 인쇄가 끝난 뒤 정리한다(안드로이드는 인쇄가 비동기로 렌더된다)
      setTimeout(clearYearPrint, 600000);
      return r;
    } catch (e) {
      clearYearPrint();
      toast('1년 PDF를 만들지 못했습니다: ' + e.message, 4200);
      return null;
    } finally { busy(false); }
  }

  /** 한 달 다이어리 PDF — 고른 달의 주간 장 + 그 달 ○월 메모 한 장 */
  async function printMonthDiary(year, month) {
    year = Number(year) || new Date().getFullYear();
    month = Math.max(1, Math.min(12, Number(month) || new Date().getMonth() + 1));
    busy(true, `${year}년 ${month}월 다이어리 PDF를 만드는 중…`);
    try {
      closeSettings();
      const r = await buildMonthPrint(year, month);
      busy(true, `${r.pages}장을 인쇄 창으로 넘기는 중…`);
      const ready = await awaitPrintReady();           // 사진 디코딩·글꼴·레이아웃 끝낸 뒤 인쇄 (v1.5.9)
      if (!ready.pages) throw new Error('인쇄할 장을 만들지 못했습니다 (그 달 기록이 비어 있는지 확인해 주세요)');
      const title = `${year}년 ${month}월 누룽지 다이어리 (${r.pages}장)`;
      if (hasBridge && typeof Bridge.saveAsPdfLandscape === 'function') {
        Bridge.saveAsPdfLandscape(title);
      } else if (hasBridge && typeof Bridge.saveAsPdf === 'function') {
        Bridge.saveAsPdf(title);
      } else {
        toast(`${r.pages}장 · 인쇄 창에서 ‘PDF로 저장’을 고르세요`, 3200);
        setTimeout(() => window.print(), 400);
      }
      toast(`${year}년 ${month}월 ${r.pages}장 · PDF로 저장 창을 엽니다`, 3400);
      setTimeout(clearYearPrint, 600000);
      return r;
    } catch (e) {
      clearYearPrint();
      toast('한 달 PDF를 만들지 못했습니다: ' + e.message, 4200);
      return null;
    } finally { busy(false); }
  }

  /* ---------------- 백업(JSON) ---------------- */
  async function buildBackup() {
    const days = await getAllDays();
    const out = [];
    for (const d of days) {
      const photos = [];
      for (const p of (d.photos || [])) {
        const rec = await getPhoto(p.id);
        if (!rec) continue;
        photos.push({
          id: rec.id, w: rec.w, h: rec.h, ts: rec.ts, dataUrl: await blobToDataUrlSafe(rec.blob),
          layout: photoLayoutOf(p)          // 날짜 칸 사진 자리·크기 (v1.1.8)
        });
      }
      out.push({
        date: d.date, weather: d.weather || null, temp: d.temp || '', shift: d.shift || null,
        mood: d.mood || '', moods: moodKeysOf(d),          // v1.3.6 — 여러 개(예전 mood 도 함께 담는다)
        memo: d.memo || '', schedules: d.schedules || [], journal: journalOf(d), photos,
        evCharge: d.evCharge || '',          // ⚡ 전기차 충전 금액 (v1.2.1)
        meals: d.meals || { breakfast: '', lunch: '', dinner: '', snack: '' },
        meds: d.meds || { done: false, time: '', note: '', morning: false, lunch: false, evening: false },
        shopping: d.shopping || [],
        account: await exportAccount(d),
        weekMemo: await exportWeekMemo(d),
        draw: normalizeDraw(d.draw),                 // ✍️ 손글씨 (v1.5.7)
        updatedAt: d.updatedAt || 0
      });
    }
    return {
      app: 'nurungji-weekly-diary', version: 3, appVersion: APP_VERSION,
      exportedAt: new Date().toISOString(), prefs: prefsPayload(),
      days: out, months: await exportMonths(), memos: await exportMemos()
    };
  }
  /** 주간 종이 MEMO 칸 — 글과 사진을 백업에 함께 담는다 (v1.4.0) */
  async function exportWeekMemo(d) {
    const wm = d && d.weekMemo;
    if (!wm || typeof wm !== 'object') return null;
    const photos = [];
    for (const p of (wm.photos || [])) {
      const rec = await getPhoto(p.id);
      if (!rec) continue;
      photos.push({
        id: rec.id, w: rec.w, h: rec.h, ts: rec.ts, dataUrl: await blobToDataUrlSafe(rec.blob),
        layout: photoLayoutOf(p)
      });
    }
    if (!String(wm.note || '').trim() && !photos.length && !drawHasInk(normalizeDraw(wm.draw))) return null;
    return { note: String(wm.note || ''), photos, draw: normalizeDraw(wm.draw) };
  }

  async function exportMonths() {
    const out = [];
    for (const m of await getAllMonths()) {
      const items = [];
      for (const it of m.items) {
        const photos = [];
        for (const p of it.photos) {
          const rec = await getPhoto(p.id);
          if (!rec) continue;
          photos.push({ id: rec.id, w: rec.w, h: rec.h, ts: rec.ts, dataUrl: await blobToDataUrlSafe(rec.blob) });
        }
        items.push({
          id: it.id, key: it.key, title: it.title, custom: !!it.custom,
          amount: it.amount || '', memo: it.memo || '', photos
        });
      }
      out.push({ month: m.month, items, updatedAt: m.updatedAt || 0 });
    }
    return out;
  }
  /** 월별 메모 — 배치(x, y, w, h)와 사진을 함께 내보낸다 */
  async function exportMemos() {
    const out = [];
    for (const m of await getAllMemos()) {
      const items = [];
      for (const it of m.items) {
        const row = { id: it.id, type: it.type, x: it.x, y: it.y, w: it.w, h: it.h, z: it.z || 1 };
        if (it.type === 'note') {
          row.text = it.text || '';
        } else {
          row.ar = it.ar || 0.75;
          row.photoId = it.photoId;
          const p = await getPhoto(it.photoId);
          if (p) {
            row.photo = { id: p.id, w: p.w || 0, h: p.h || 0, ts: p.ts || 0, dataUrl: await blobToDataUrlSafe(p.blob || p.thumb) };
          }
        }
        items.push(row);
      }
      out.push({ month: m.month, note: m.note || '', items, updatedAt: m.updatedAt || 0 });
    }
    return out;
  }
  async function exportAccount(d) {
    const acc = d.account || {};
    const photos = [];
    for (const p of (acc.photos || [])) {
      const rec = await getPhoto(p.id);
      if (!rec) continue;
      photos.push({ id: rec.id, w: rec.w, h: rec.h, ts: rec.ts, dataUrl: await blobToDataUrlSafe(rec.blob) });
    }
    return {
      amount: acc.amount || '', profit: acc.profit || '', pension: acc.pension || '', isa: acc.isa || '',
      amountAuto: !!acc.amountAuto, amountManual: !!acc.amountManual,
      note: acc.note || '', index: acc.index || null, photos
    };
  }
  function blobToDataUrl(blob) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(fr.result);
      fr.onerror = () => reject(fr.error);
      fr.readAsDataURL(blob);
    });
  }
  /** 사진 한 장을 dataURL 로 — 읽지 못하는 사진(원본 파일이 사라진 경우 등)은 null 로 넘겨
      백업·PDF 전체가 멈추지 않게 한다 (v1.3.4) */
  async function blobToDataUrlSafe(blob) {
    try { return await blobToDataUrl(blob); }
    catch (e) { console.warn('사진을 읽지 못해 건너뜁니다', e && e.message); return null; }
  }
  function dataUrlToBlob(dataUrl) {
    const [head, b64] = dataUrl.split(',');
    const mime = (head.match(/:(.*?);/) || [])[1] || 'image/jpeg';
    return new Blob([b64ToBytes(b64)], { type: mime });
  }
  async function applyBackup(obj, mode) {
    if (!obj || !Array.isArray(obj.days)) throw new Error('백업 파일 형식이 아닙니다');
    let n = 0, photoCount = 0;
    for (const d of obj.days) {
      if (!d || !/^\d{4}-\d{2}-\d{2}$/.test(d.date)) continue;
      const merged = mode === 'merge' ? await getDay(d.date) : emptyDay(d.date);
      if (d.weather !== undefined && d.weather !== null) merged.weather = d.weather;
      if (d.temp) merged.temp = d.temp;
      if (d.shift) merged.shift = d.shift;
      if (Array.isArray(d.moods)) {
        const list = d.moods.filter(k => MOOD_KEYS.has(k));
        if (list.length) setMoods(merged, list);
      } else if (typeof d.mood === 'string' && MOOD_KEYS.has(d.mood)) {
        setMoods(merged, [d.mood]);
      }
      if (d.memo) merged.memo = d.memo;
      if (d.evCharge !== undefined && d.evCharge !== null) merged.evCharge = onlyDigits(d.evCharge);   // ⚡ 전기차 충전
      if (d.meals && typeof d.meals === 'object') {
        ['breakfast', 'lunch', 'dinner', 'snack'].forEach(k => { if (d.meals[k]) merged.meals[k] = d.meals[k]; });
      }
      if (d.meds && typeof d.meds === 'object') {
        // 새 형식(done + time)과 예전 형식(아침·점심·저녁) 둘 다 받아들인다.
        const legacy = MED_LEGACY_KEYS.some(k => d.meds[k]);
        if (d.meds.done === true || legacy) {
          merged.meds.done = true;
          if (/^\d{2}:\d{2}$/.test(d.meds.time || '')) merged.meds.time = d.meds.time;
        } else if (d.meds.done === false) {
          merged.meds.done = false;
          merged.meds.time = '';
        }
        if (d.meds.note) merged.meds.note = d.meds.note;
      }
      if (Array.isArray(d.shopping)) {
        const shopSeen = new Set((merged.shopping || []).map(i => i.text));
        merged.shopping = merged.shopping || [];
        for (const it of d.shopping) {
          if (!it || !it.text || shopSeen.has(it.text)) continue;
          shopSeen.add(it.text);
          merged.shopping.push({ id: it.id || newId(), text: it.text, done: !!it.done });
        }
      }
      if (d.account && typeof d.account === 'object') {
        ['amount', 'profit', 'pension', 'isa', 'note'].forEach(k => { if (d.account[k]) merged.account[k] = d.account[k]; });
        ['amountAuto', 'amountManual'].forEach(k => { if (typeof d.account[k] === 'boolean') merged.account[k] = d.account[k]; });
        if (d.account.index && typeof d.account.index === 'object') merged.account.index = d.account.index;
        const accIds = new Set((merged.account.photos || []).map(p => p.id));
        merged.account.photos = merged.account.photos || [];
        for (const p of (d.account.photos || [])) {
          if (!p || !p.dataUrl || accIds.has(p.id)) continue;
          const blob = dataUrlToBlob(p.dataUrl);
          const rec = {
            id: p.id || newId(), day: d.date, cat: 'account', blob, thumb: await makeThumb(blob),
            w: p.w || 0, h: p.h || 0, ts: p.ts || Date.now()
          };
          await putPhoto(rec);
          merged.account.photos.push({ id: rec.id, w: rec.w, h: rec.h, ts: rec.ts });
          accIds.add(rec.id);
          photoCount++;
        }
      }
      const seen = new Set((merged.schedules || []).map(s => (s.time || '') + '|' + s.title));
      merged.schedules = merged.schedules || [];
      for (const s of (d.schedules || [])) {
        const key = (s.time || '') + '|' + s.title;
        if (seen.has(key)) continue;
        seen.add(key);
        merged.schedules.push({ id: s.id || newId(), time: s.time || '', title: s.title || '', done: !!s.done, src: s.src });
      }
      // 📔 일일일지 (v1.5.9) — 같은 id 는 한 번만, 같은 시간·제목·내용도 한 번만 담는다
      if (Array.isArray(d.journal)) {
        const have = new Set((merged.journal || []).map(j => j.id));
        const same = new Set((merged.journal || []).map(j => (j.time || '') + '|' + (j.title || '') + '|' + (j.text || '')));
        const add = [];
        for (const j of d.journal) {
          if (!j || typeof j !== 'object') continue;
          const key = (j.time || '') + '|' + (j.title || '') + '|' + (j.text || '');
          if ((j.id && have.has(j.id)) || same.has(key)) continue;
          if (!j.title && !j.text) continue;
          add.push({ id: j.id || newId(), time: normalizeHM(j.time || ''), title: String(j.title || ''), text: String(j.text || ''), at: Number(j.at) || 0 });
          if (j.id) have.add(j.id);
          same.add(key);
        }
        merged.journal = normalizeJournal((merged.journal || []).concat(add));
      }
      merged.photos = (mode === 'merge' ? (merged.photos || []) : []);
      const haveIds = new Set(merged.photos.map(p => p.id));
      for (const p of (d.photos || [])) {
        const L = photoLayoutOf(p);                       // 백업에 담긴 사진 자리·크기
        const exist = merged.photos.find(x => x.id === p.id);
        if (exist) { if (L && !exist.layout) exist.layout = L; continue; }
        if (!p.dataUrl) continue;
        const blob = dataUrlToBlob(p.dataUrl);
        const rec = {
          id: p.id || newId(), day: d.date, blob, thumb: await makeThumb(blob),
          w: p.w || 0, h: p.h || 0, ts: p.ts || Date.now()
        };
        await putPhoto(rec);
        const row = { id: rec.id, w: rec.w, h: rec.h, ts: rec.ts };
        if (L) row.layout = L;
        merged.photos.push(row);
        haveIds.add(rec.id);
        photoCount++;
      }
      // 주간 MEMO 칸 (v1.4.0) — 글이 있으면 담고, 사진은 원본을 다시 담는다
      if (normalizeDraw(d.draw)) merged.draw = normalizeDraw(d.draw);   // ✍️ 손글씨 (v1.5.7)
      if (d.weekMemo && typeof d.weekMemo === 'object') {
        const wm = weekMemoOf(merged);
        if (typeof d.weekMemo.note === 'string' && d.weekMemo.note) wm.note = d.weekMemo.note;
        if (normalizeDraw(d.weekMemo.draw)) wm.draw = normalizeDraw(d.weekMemo.draw);
        const have = new Set(wm.photos.map(p => p.id));
        for (const p of (d.weekMemo.photos || [])) {
          const L = photoLayoutOf(p);
          const exist = wm.photos.find(x => x.id === p.id);
          if (exist) { if (L && !exist.layout) exist.layout = L; continue; }
          if (!p.dataUrl || have.has(p.id)) continue;
          const blob = dataUrlToBlob(p.dataUrl);
          const rec = {
            id: p.id || newId(), day: d.date, cat: 'week', blob, thumb: await makeThumb(blob),
            w: p.w || 0, h: p.h || 0, ts: p.ts || Date.now()
          };
          await putPhoto(rec);
          const row = { id: rec.id, w: rec.w, h: rec.h, ts: rec.ts };
          if (L) row.layout = L;
          wm.photos.push(row);
          have.add(rec.id);
          photoCount++;
        }
        if (!wm.note && !wm.photos.length && !drawHasInk(normalizeDraw(wm.draw))) delete merged.weekMemo;
      }
      await putDay(merged);
      n++;
    }
    let monthCount = 0;
    for (const m of (obj.months || [])) {
      if (!m || !/^\d{4}-\d{2}$/.test(m.month || '')) continue;
      const cur = await getMonth(m.month);
      for (const it of (m.items || [])) {
        if (!it) continue;
        let dst = cur.items.find(x => it.key && x.key === it.key)
          || cur.items.find(x => it.id && x.id === it.id)
          || cur.items.find(x => x.title === it.title);
        if (!dst) {
          dst = {
            id: it.id || newId(), key: it.key || 'custom', title: it.title || '항목',
            custom: !!it.custom, amount: '', memo: '', photos: []
          };
          cur.items.push(dst);
        }
        if (it.amount) dst.amount = it.amount;
        if (it.memo) dst.memo = it.memo;
        if (it.title && dst.custom) dst.title = it.title;
        const have = new Set(dst.photos.map(p => p.id));
        for (const p of (it.photos || [])) {
          if (!p || !p.dataUrl || have.has(p.id)) continue;
          const blob = dataUrlToBlob(p.dataUrl);
          const rec = {
            id: p.id || newId(), day: m.month, cat: 'month', blob, thumb: await makeThumb(blob),
            w: p.w || 0, h: p.h || 0, ts: p.ts || Date.now()
          };
          await putPhoto(rec);
          dst.photos.push({ id: rec.id, w: rec.w, h: rec.h, ts: rec.ts });
          have.add(rec.id);
          photoCount++;
        }
      }
      await putMonth(cur);
      monthCount++;
    }
    // 월별 메모 캔버스 — 같은 달은 아이디 기준으로 합쳐 두 번 가져와도 겹치지 않는다
    let memoCount = 0;
    for (const m of (obj.memos || [])) {
      if (!m || !/^\d{4}-\d{2}$/.test(m.month || '')) continue;
      const cur = await getMemo(m.month);
      if (typeof m.note === 'string' && m.note) cur.note = m.note;
      for (const it of (m.items || [])) {
        if (!it || (it.type !== 'photo' && it.type !== 'note')) continue;
        if (cur.items.some(x => x.id === it.id)) continue;
        if (it.type === 'note') {
          cur.items.push({
            id: it.id, type: 'note', text: typeof it.text === 'string' ? it.text : '',
            x: it.x, y: it.y, w: it.w, h: it.h, z: it.z || 1
          });
          continue;
        }
        let photoId = it.photoId || '';
        if (it.photo && it.photo.dataUrl) {
          const pid = it.photo.id || it.id;
          if (!(await getPhoto(pid))) {
            const blob = dataUrlToBlob(it.photo.dataUrl);
            await putPhoto({
              id: pid, day: m.month, cat: 'memo', blob, thumb: await makeThumb(blob),
              w: it.photo.w || 0, h: it.photo.h || 0, ts: it.photo.ts || Date.now()
            });
            photoCount++;
          }
          photoId = pid;
        }
        if (!photoId) continue;
        cur.items.push({
          id: it.id, type: 'photo', photoId: photoId, ar: it.ar || 0.75,
          x: it.x, y: it.y, w: it.w, h: it.h, z: it.z || 1
        });
      }
      await putMemo(cur);
      memoCount++;
    }
    // 📋 일간 화면 항목 설정 (v1.5.9) — 백업에 함께 담아 기기를 옰길 때도 그대로
    if (obj.prefs && typeof obj.prefs === 'object') applyPrefs(obj.prefs);
    return { days: n, photos: photoCount, months: monthCount, memos: memoCount };
  }
  async function makeThumb(blob) {
    try {
      const file = new File([blob], 'x.jpg', { type: blob.type || 'image/jpeg' });
      const { img, url } = await loadImage(file);
      const c = document.createElement('canvas');
      drawTo(c, img, 240);
      URL.revokeObjectURL(url);
      return await canvasBlob(c, 0.7);
    } catch (e) { return blob; }
  }

  async function exportJson() {
    busy(true, '백업 파일을 만드는 중…');
    try {
      const data = await buildBackup();
      const text = JSON.stringify(data);
      const name = `누룽지_위클리다이어리_${todayStr()}.json`;
      if (hasBridge) await saveTextNative(name, text);
      else {
        const blob = new Blob([text], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = name;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      }
      settings.lastExportAt = Date.now();
      saveSettings();
      $('#exportInfo').textContent = `내보냄 · ${data.days.length}일 · ${(text.length / 1048576).toFixed(1)}MB · ${new Date().toLocaleString('ko-KR')}`;
      toast('백업 파일을 저장했습니다');
    } catch (e) {
      toast('내보내기 실패: ' + e.message, 4000);
    } finally { busy(false); }
  }
  async function saveTextNative(name, text) {
    const id = 's' + (++netSeq);
    const p = new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
    Bridge.saveBegin(id, name, 'application/json');
    const bytes = new TextEncoder().encode(text);
    const CHUNK = 280000;
    for (let off = 0; off < bytes.length; off += CHUNK) Bridge.saveChunk(id, bytesToB64(bytes.subarray(off, off + CHUNK)));
    Bridge.saveEnd(id);
    return await p;
  }
  async function importJsonFile() {
    const text = hasBridge ? await pickTextNative('application/json,.json') : await pickTextBrowser('application/json,.json');
    if (text == null) return;
    const obj = readJSON(text);
    if (!obj || !obj.days) { toast('백업 파일을 읽을 수 없습니다', 3500); return; }
    const ok = await confirmDialog('백업 가져오기', `${obj.days.length}일치 기록을 가져옵니다. 같은 날짜의 기록은 합쳐집니다(사진·일정 중복 제외).`);
    if (!ok) return;
    busy(true, '가져오는 중…');
    try {
      const r = await applyBackup(obj, 'merge');
      toast(`${r.days}일 · 사진 ${r.photos}장 · 월별 메모 ${r.memos || 0}달을 가져왔습니다`, 3800);
      await refreshCurrentView();
    } catch (e) { toast('가져오기 실패: ' + e.message, 4000); }
    finally { busy(false); }
  }
  function pickTextBrowser(accept) {
    return new Promise(resolve => {
      const inp = document.createElement('input');
      inp.type = 'file';
      inp.accept = accept;
      inp.onchange = () => {
        const f = inp.files && inp.files[0];
        if (!f) return resolve(null);
        const fr = new FileReader();
        fr.onload = () => resolve(fr.result);
        fr.onerror = () => resolve(null);
        fr.readAsText(f);
      };
      inp.click();
    });
  }
  async function pickTextNative(mime) {
    const id = 'p' + (++netSeq);
    const info = await new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
    Bridge.pickFile(id, mime);
    const i2 = await info;
    if (!i2.ok) return null;
    const parts = [];
    let off = 0;
    while (off < i2.size) {
      const b64 = Bridge.pickCacheRead(id, off, 240000);
      if (!b64) break;
      const bytes = b64ToBytes(b64);
      parts.push(bytes);
      off += bytes.length;
    }
    Bridge.pickCacheClear(id);
    const total = parts.reduce((n, b) => n + b.length, 0);
    const all = new Uint8Array(total);
    let o = 0;
    for (const b of parts) { all.set(b, o); o += b.length; }
    return new TextDecoder().decode(all);
  }
  async function refreshCurrentView() {
    if (state.view === 'week') return renderWeek();
    if (state.view === 'memo') return renderMemo();
    state.dayData = await getDay(state.day);
    return renderDay();
  }

  /* ---------------- 구글 인증 (원터치 + 예전 방식) ---------------- */
  /** 캘린더 요청에 쓸 키 — 원터치로 연결했으면 네이티브 계정, 아니면 예전 클라이언트 ID */
  function calKey() { return settings.googleNative ? NATIVE_KEY : (settings.calClientId || ''); }
  /** 드라이브 요청에 쓸 키 */
  function driveKey() { return settings.googleNative ? NATIVE_KEY : (settings.driveClientId || ''); }

  function shortScopes(list) {
    const names = {
      openid: '계정 확인',
      [SCOPE_EMAIL]: '이메일',
      [SCOPE_CAL]: '캘린더 읽기',
      [SCOPE_DRIVE]: '드라이브 파일',
      [SCOPE_DRIVE_READ]: '드라이브 읽기'
    };
    return (list || []).map(s => names[s] || String(s).split('/').pop()).join(' · ');
  }

  /** 설정 화면의 구글 연결 카드·버튼 상태를 다시 그린다. */
  function paintGoogle() {
    const card = $('#googleCard');
    if (!card) return;
    const on = !!settings.googleNative;
    card.classList.toggle('on', on);
    $('#googleState').textContent = on ? '연결됨' : '연결 안 됨';
    $('#googleEmail').textContent = on
      ? (settings.googleEmail || '연결된 구글 계정')
      : (hasBridge ? '폰에 로그인된 구글 계정을 골라 승인만 하면 됩니다.' : '앱(APK)에서만 연결할 수 있습니다 · 지금은 미리보기');
    const btn = $('#googleConnect');
    if (btn) btn.textContent = on ? '계정 변경' : '연결';
    const sc = $('#googleScopes');
    if (sc) sc.textContent = '허용 권한 · ' + (on ? (shortScopes(settings.googleScopes) || '캘린더 읽기 · 드라이브 파일') : '캘린더 읽기 · 드라이브 파일(백업)');
    const off = $('#googleDisconnect');
    if (off) off.disabled = !on && !settings.calClientId && !settings.driveClientId;
  }

  /** 네이티브 저장소의 연결 상태를 읽어 화면에 반영한다. */
  async function refreshGoogleState() {
    if (hasBridge && Bridge.googleState) {
      let st = null;
      try { st = readJSON(Bridge.googleState()); } catch (e) { st = null; }
      if (st && typeof st === 'object') {
        settings.googleNative = !!st.connected;
        settings.googleEmail = st.email || '';
        settings.googleExpiresAt = st.expiresAt || 0;
        settings.googleScopes = st.scopes || [];
        saveSettings();
      }
    }
    paintGoogle();
  }

  /** 원터치 연결 — 폰에 로그인된 계정을 고르고 권한만 승인하면 끝. */
  async function googleConnectNative() {
    if (!hasBridge || !Bridge.googleSignIn) {
      toast('구글 연결은 앱(APK)에서만 동작합니다. 미리보기에서는 .ics·파일 백업을 쓰세요.', 4200);
      return false;
    }
    let ok = false;
    busy(true, '구글 계정을 고르는 중…');
    try {
      const res = await bridgeCall(id => Bridge.googleSignIn(id, NATIVE_SCOPES.join(' ')));
      if (res && res.ok) {
        settings.googleNative = true;
        settings.googleEmail = res.email || '';
        settings.googleExpiresAt = res.expiresAt || 0;
        settings.googleScopes = res.scopes || [];
        saveSettings();
        paintGoogle();
        updateSyncLabels();
        toast('구글 연결 완료' + (res.email ? ' · ' + res.email : ''), 3500);
        ok = true;
      } else {
        toast('연결 실패: ' + ((res && res.error) || '알 수 없는 오류'), 5200);
      }
    } catch (e) {
      toast('연결 실패: ' + e.message, 4500);
    } finally { busy(false); }
    // 연결 직후 이번 주 캘린더를 바로 가져온다
    if (ok) { try { await syncCalendar(1); } catch (e) { /* 동기화 실패는 toast 로 이미 안내됨 */ } }
    return ok;
  }

  async function googleDisconnectAll() {
    const ok = await confirmDialog('구글 연결 해제', '앱에 저장된 구글 토큰을 지웁니다. 기록·사진·일정은 그대로 남습니다.');
    if (!ok) return;
    try {
      if (hasBridge && Bridge.googleSignOut) Bridge.googleSignOut();
      if (hasBridge && Bridge.googleDisconnect) {
        if (settings.driveClientId) Bridge.googleDisconnect(settings.driveClientId);
        if (settings.calClientId) Bridge.googleDisconnect(settings.calClientId);
      }
    } catch (e) { /* 무시 */ }
    settings.googleNative = false;
    settings.googleEmail = '';
    settings.googleExpiresAt = 0;
    settings.googleScopes = [];
    saveSettings();
    paintGoogle();
    updateSyncLabels();
    toast('구글 연결을 해제했습니다');
  }

  /** 요청 전에 토큰이 살아 있는지 확인한다(만료됐으면 조용히 다시 받아 온다). */
  async function ensureGoogle(key, scope, label) {
    if (!key) {
      openSettings();
      toast('먼저 구글 계정을 연결해 주세요', 3200);
      return false;
    }
    if (key === NATIVE_KEY) {
      if (!hasBridge) return false;
      if ((settings.googleExpiresAt || 0) - Date.now() > 120000) return true;
      try {
        const res = await bridgeCall(id => Bridge.googleToken(id));
        if (res && res.ok) {
          settings.googleExpiresAt = res.expiresAt || 0;
          settings.googleEmail = res.email || settings.googleEmail;
          saveSettings();
          paintGoogle();
          return true;
        }
        toast('구글 연결을 다시 확인해 주세요: ' + ((res && res.error) || ''), 4200);
        return false;
      } catch (e) {
        toast('구글 연결 확인 실패: ' + e.message, 4000);
        return false;
      }
    }
    if (!(await googleConnected(key))) return await googleConnect(key, scope, label);
    return true;
  }

  async function googleConnect(clientId, scope, label) {
    if (!clientId) { toast('클라이언트 ID를 먼저 입력하세요'); return false; }
    if (!hasBridge) {
      toast('구글 연결은 앱(APK)에서만 동작합니다. 미리보기에서는 .ics·파일 백업을 이용하세요.', 4200);
      return false;
    }
    busy(true, '구글 로그인 창을 여는 중…');
    try {
      const res = await bridgeCall(id => Bridge.googleConnect(id, clientId, settings.clientSecret || '', scope));
      if (res && res.ok) { toast(label + ' 연결 완료'); return true; }
      toast('연결 실패: ' + ((res && res.error) || '알 수 없는 오류'), 4500);
      return false;
    } catch (e) {
      toast('연결 실패: ' + e.message, 4500);
      return false;
    } finally { busy(false); }
  }
  async function googleConnected(clientId) {
    if (clientId === NATIVE_KEY) return !!settings.googleNative;
    if (!clientId) return false;
    if (!hasBridge) return !!memTokens[clientId];
    try { return !!(await Promise.resolve(Bridge.googleConnected(clientId))); } catch (e) { return false; }
  }

  /* ---------------- 구글 캘린더 ---------------- */
  /** 일정·메모가 많은 날 — 주간 칸 안 간격·줄 간격·글자를 자동으로 살짝 좁힌다 (v1.2.3)
      일정 3개 이상이거나 적은 줄 수가 6줄을 넘으면 dense1, 5개·9줄을 넘으면 dense2. */
  function cellDensityClass(day) {
    if (!day) return '';
    const sched = (day.schedules || []).length;
    const memo = String(day.memo || '').trim();
    const memoTxt = memo.replace(/\n/g, '');
    const memoLines = memo ? Math.max(memo.split('\n').length, Math.ceil(memoTxt.length / 20)) : 0;
    const extras = ((day.meds && day.meds.note) ? 1 : 0)
      + ((day.meals && (day.meals.lunch || day.meals.dinner)) ? 1 : 0)
      + journalOf(day).length;          // 📔 일일일지도 칸을 차지한다 (v1.5.9)
    const lines = sched + memoLines + extras;
    // v1.3.0 — 일정 4개 이상이거나 8줄을 넘을 때만 그 칸만 살짝 좁힌다
    if (sched >= 6 || lines >= 12) return ' dense2';
    if (sched >= 4 || lines >= 8) return ' dense1';
    return '';
  }

  function shiftFromTitle(title) {
    const t = String(title || '');
    if (/휴일\s*근무|공휴일\s*근무|holiday\s*work/i.test(t)) return 'holiday';   // v1.2.3 먼저 본다
    if (/오후\s*반차|반차\s*\(?\s*오후/.test(t)) return 'halfpm';
    if (/휴무|비번|쉬는날|휴일|\bOFF\b/i.test(t)) return 'off';
    if (/병가|조퇴/.test(t)) return 'sick';                  // 예전 기록 호환
    if (/휴가|연차|반차|월차|vacation/i.test(t)) return 'vacation';
    if (/야간|나이트|심야|night/i.test(t)) return 'night';   // 예전 기록 호환
    if (/오전|아침|주간|데이|morning|\bAM\b/i.test(t)) return 'morning';
    if (/오후|저녁|이브닝|evening|\bPM\b/i.test(t)) return 'afternoon';
    return null;
  }
  function newId() { return 'i' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6); }

  async function syncCalendar(rangeWeeks) {
    const key = calKey();
    if (!(await ensureGoogle(key, SCOPE_CAL, '구글 캘린더'))) return;
    busy(true, '캘린더에서 일정을 가져오는 중…');
    try {
      const from = addDays(state.weekStart, -7);
      const to = addDays(state.weekStart, 7 * (rangeWeeks || 1) + 7);
      const url = 'https://www.googleapis.com/calendar/v3/calendars/primary/events' +
        '?singleEvents=true&orderBy=startTime&maxResults=250' +
        '&timeMin=' + encodeURIComponent(new Date(from.getFullYear(), from.getMonth(), from.getDate(), 0, 0, 0).toISOString()) +
        '&timeMax=' + encodeURIComponent(new Date(to.getFullYear(), to.getMonth(), to.getDate(), 23, 59, 59).toISOString());
      const res = await netRequest(key, 'GET', url, {});
      if (res.status !== 200) throw new Error('HTTP ' + res.status + ' ' + (res.body || '').slice(0, 160));
      const data = readJSON(res.body) || {};
      const items = data.items || [];
      const byDate = {};
      for (const ev of items) {
        if (ev.status === 'cancelled') continue;
        const st = ev.start || {};
        const title = ev.summary || '(제목 없음)';
        let dateStr, time = '';
        if (st.date) dateStr = st.date;
        else if (st.dateTime) {
          const dt = new Date(st.dateTime);
          dateStr = ymd(dt);
          time = pad(dt.getHours()) + ':' + pad(dt.getMinutes());
        } else continue;
        (byDate[dateStr] = byDate[dateStr] || []).push({ gid: ev.id, title, time });
      }
      let added = 0, shiftSet = 0;
      for (const dateStr of Object.keys(byDate)) {
        const day = await getDay(dateStr);
        const seen = new Set(day.schedules.map(s => (s.time || '') + '|' + s.title));
        const gseen = new Set(day.schedules.filter(s => s.gid).map(s => s.gid));
        for (const ev of byDate[dateStr]) {
          if (gseen.has(ev.gid)) continue;
          const key = ev.time + '|' + ev.title;
          if (seen.has(key)) continue;
          seen.add(key); gseen.add(ev.gid);
          day.schedules.push({ id: newId(), time: ev.time, title: ev.title, done: false, src: 'google', gid: ev.gid });
          added++;
        }
        if (!day.shift) {
          for (const ev of byDate[dateStr]) {
            const s = shiftFromTitle(ev.title);
            if (s) { day.shift = s; shiftSet++; break; }
          }
        }
        if (added || shiftSet) await putDay(day);
      }
      settings.lastSyncAt = Date.now();
      saveSettings();
      updateSyncLabels();
      toast(`캘린더 동기화 완료 · 일정 ${added}개 추가, 근무조 ${shiftSet}일 반영`, 4000);
      await refreshCurrentView();
    } catch (e) {
      toast('동기화 실패: ' + e.message, 4500);
    } finally { busy(false); }
  }

  /* ---------------- 구글 캘린더 .ics (파일 · 비공개 주소) ----------------
     v1.7.1 — 구글 캘린더 'iCal 형식의 비공개 주소'를 한 번 넣어 두면 만료 없이
     일정을 계속 불러온다. 주소(.ics URL)는 개인 비밀 주소라 이 기기 설정
     (localStorage 의 nurungji.settings.v1)에만 두고, 동기화 파일·백업 JSON·공개 저장소에는
     넣지 않는다. 불러온 일정 자체는 기존 다이어리 일정(day.schedules)에 합쳐서
     다른 기록과 똑같이 GitHub 동기화로 기기 간에 함께 본다. */
  const ICAL_SETTINGS_URL = 'https://calendar.google.com/calendar/u/0/r/settings';
  const ICS_REFRESH_MS = 6 * 60 * 60 * 1000;      // 자동으로 다시 불러오는 간격 (6시간)
  const ICS_MAX_EVENTS = 4000;                    // 한 번에 넣는 최대 일정 수
  const ICS_MAX_OCCURRENCES = 800;                // 일정(반복) 하나에서 펼치는 최대 횟수
  const ICS_CORS_NOTE = 'iPad 웹에서는 보안상 직접 읽기가 막힐 수 있어, 폰/PC에서 불러온 일정이 GitHub 동기화로 함께 보입니다';
  const KST_OFFSET_MS = 9 * 60 * 60 * 1000;

  /* ── 날짜 글자(YYYY-MM-DD) 다루기 — 기기 시간대와 상관없이 그 날짜 그대로 ── */
  function icsYmdMs(ds) {
    const a = String(ds || '').split('-').map(Number);
    return Date.UTC(a[0] || 1970, (a[1] || 1) - 1, a[2] || 1);
  }
  function icsMsYmd(ms) {
    const d = new Date(ms);
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  }
  function icsAddDate(ds, n) { return icsMsYmd(icsYmdMs(ds) + n * 86400000); }
  function icsDateDiff(a, b) { return Math.round((icsYmdMs(b) - icsYmdMs(a)) / 86400000); }
  function icsDaysInMonth(y, m) { return new Date(Date.UTC(y, m, 0)).getUTCDate(); }
  function icsAddMonths(y, m, k) {
    const t = (y * 12) + (m - 1) + k;
    return { y: Math.floor(t / 12), m: ((t % 12) + 12) % 12 + 1 };
  }
  const ICS_WD = { SU: 0, MO: 1, TU: 2, WE: 3, TH: 4, FR: 5, SA: 6 };

  /* ── 글자 풀기 · 이스케이프 해제 ── */
  function unfoldICS(text) {
    const raw = String(text || '').replace(/^\uFEFF/, '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
    const out = [];
    for (const line of raw) {
      // 줄바꿈 접힘: 다음 줄이 공백·탭으로 시작하면 앞 줄에 이어 붙인다 (RFC 5545 §3.1)
      if (/^[ \t]/.test(line) && out.length) out[out.length - 1] += line.slice(1);
      else out.push(line);
    }
    return out;
  }
  function decodeICSText(v) {
    return String(v == null ? '' : v)
      .replace(/\\([nN,;\\])/g, (m, c) => (c === ',' ? ',' : c === ';' ? ';' : c === '\\' ? '\\' : '\n'))
      .replace(/=\?UTF-8\?B\?([^?]+)\?=/gi, (m, b64) => {
        try { return new TextDecoder().decode(b64ToBytes(b64)); } catch (e) { return m; }
      });
  }
  /** 일정 제목 — 줄바꿈·여러 공백을 한 칸으로 */
  function icsTitleText(v) { return decodeICSText(v).replace(/\s+/g, ' ').trim(); }

  /* ── 시간대: 한국 시간(UTC+9) 기준으로 맞춘다 ── */
  function icsKstFromMs(ms) {
    const d = new Date(ms + KST_OFFSET_MS);
    return {
      date: `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`,
      time: `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`
    };
  }
  /** 그 지역(IANA 이름)의 벽시계 → UTC ms. 서울·일본은 고정 +9, 모르는 이름도 한국 시간으로 본다 */
  function icsZonedToUtcMs(y, mo, d, hh, mi, ss, tzid) {
    const guess = Date.UTC(y, mo - 1, d, hh, mi, ss || 0);
    if (!tzid) return guess - KST_OFFSET_MS;
    if (/^(UTC|Etc\/UTC|GMT|Etc\/GMT|Zulu)$/i.test(tzid)) return guess;
    if (/^(Asia\/Seoul|Asia\/Pyongyang|ROK|Japan|Asia\/Tokyo)$/i.test(tzid)) return guess - KST_OFFSET_MS;
    try {
      const fmt = new Intl.DateTimeFormat('en-US', {
        timeZone: tzid, hour12: false, hourCycle: 'h23',
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit'
      });
      let utc = guess;
      for (let i = 0; i < 2; i++) {
        const p = {};
        fmt.formatToParts(new Date(utc)).forEach(x => { p[x.type] = x.value; });
        const wall = Date.UTC(+p.year, +p.month - 1, +p.day, (+p.hour) % 24, +p.minute, +p.second);
        utc = guess - (wall - utc);
      }
      return utc;
    } catch (e) {
      return guess - KST_OFFSET_MS;
    }
  }
  /** DTSTART/DTEND 값 읽기 — 날짜만(VALUE=DATE)이면 종일 일정 */
  function icsDateTimeParts(raw, params) {
    const s = String(raw || '').trim();
    const m = s.match(/^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$/);
    if (!m) return null;
    const isDateOnly = m[4] === undefined || /^DATE$/i.test(String((params && params.VALUE) || ''));
    if (isDateOnly) {
      return { allDay: true, date: `${m[1]}-${m[2]}-${m[3]}`, time: '', hh: 0, mi: 0, ss: 0, z: false, tzid: '' };
    }
    return {
      allDay: false, date: `${m[1]}-${m[2]}-${m[3]}`, time: `${m[4]}:${m[5]}`,
      hh: +m[4], mi: +m[5], ss: +(m[6] || 0), z: !!m[7],
      tzid: String((params && params.TZID) || '')
    };
  }
  /** UTC(Z)·TZID·서울/기기 시간 → 한국 시간의 {date, time} */
  function icsStartToKst(p) {
    if (!p) return null;
    if (p.allDay) return { date: p.date, time: '', allDay: true };
    const a = p.date.split('-').map(Number);
    if (p.z) {
      const k = icsKstFromMs(Date.UTC(a[0], a[1] - 1, a[2], p.hh, p.mi, p.ss || 0));
      return { date: k.date, time: k.time, allDay: false };
    }
    const tz = p.tzid || '';
    if (!tz || /^(Asia\/Seoul|Asia\/Pyongyang|ROK)$/i.test(tz)) return { date: p.date, time: p.time, allDay: false };
    const k = icsKstFromMs(icsZonedToUtcMs(a[0], a[1], a[2], p.hh, p.mi, p.ss || 0, tz));
    return { date: k.date, time: k.time, allDay: false };
  }
  /** 그 값이 가리키는 실제 시각(UTC ms) — UNTIL 비교용 */
  function icsPartInstantMs(p) {
    const a = p.date.split('-').map(Number);
    if (p.allDay) return Date.UTC(a[0], a[1] - 1, a[2], 23, 59, 59);
    if (p.z) return Date.UTC(a[0], a[1] - 1, a[2], p.hh, p.mi, p.ss || 0);
    const tz = p.tzid || '';
    if (!tz || /^(Asia\/Seoul|Asia\/Pyongyang|ROK)$/i.test(tz)) {
      return Date.UTC(a[0], a[1] - 1, a[2], p.hh, p.mi, p.ss || 0) - KST_OFFSET_MS;
    }
    return icsZonedToUtcMs(a[0], a[1], a[2], p.hh, p.mi, p.ss || 0, tz);
  }
  /** 반복 일정의 그 지역 날짜(YYYY-MM-DD)에 시작 시각을 얹어 한국 시간으로 */
  function icsLocalDateToKstStart(ev, localDate) {
    const s = ev.start;
    if (s.allDay) return { date: localDate, time: '', allDay: true };
    const a = localDate.split('-').map(Number);
    if (s.z) {
      const k = icsKstFromMs(Date.UTC(a[0], a[1] - 1, a[2], s.hh, s.mi, 0));
      return { date: k.date, time: k.time, allDay: false };
    }
    const tz = s.tzid || '';
    if (!tz || /^(Asia\/Seoul|Asia\/Pyongyang|ROK)$/i.test(tz)) return { date: localDate, time: s.time, allDay: false };
    const k = icsKstFromMs(icsZonedToUtcMs(a[0], a[1], a[2], s.hh, s.mi, 0, tz));
    return { date: k.date, time: k.time, allDay: false };
  }

  /* ── VCALENDAR / VEVENT 읽기 ── */
  function icsSplitHead(head) {
    const parts = [];
    let cur = '', q = false;
    for (const ch of String(head || '')) {
      if (ch === '"') { q = !q; cur += ch; }
      else if (ch === ';' && !q) { parts.push(cur); cur = ''; }
      else cur += ch;
    }
    parts.push(cur);
    const out = { name: String(parts.shift() || '').trim().toUpperCase(), params: {} };
    for (const seg of parts) {
      const i = seg.indexOf('=');
      if (i < 0) continue;
      out.params[seg.slice(0, i).trim().toUpperCase()] = seg.slice(i + 1).trim().replace(/^"|"$/g, '');
    }
    return out;
  }
  function icsDurationDays(dur) {
    const m = String(dur || '').toUpperCase().match(/^P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/);
    if (!m) return 1;
    const hours = (+(m[3] || 0)) + (+(m[4] || 0)) / 60 + (+(m[5] || 0)) / 3600;
    return Math.max(1, (+(m[1] || 0) * 7) + (+(m[2] || 0)) + Math.floor(hours / 24));
  }
  function parseRRule(raw) {
    const r = { freq: '', interval: 1, count: 0, untilRaw: '', byday: [], bymonthday: [], bymonth: [], wkst: 'MO' };
    for (const seg of String(raw || '').split(';')) {
      const i = seg.indexOf('=');
      if (i < 0) continue;
      const k = seg.slice(0, i).trim().toUpperCase(), v = seg.slice(i + 1).trim();
      if (k === 'FREQ') r.freq = v.toUpperCase();
      else if (k === 'INTERVAL') r.interval = Math.max(1, parseInt(v, 10) || 1);
      else if (k === 'COUNT') r.count = Math.max(0, parseInt(v, 10) || 0);
      else if (k === 'UNTIL') r.untilRaw = v;
      else if (k === 'BYDAY') r.byday = v.split(',').map(s => s.trim().toUpperCase()).filter(Boolean);
      else if (k === 'BYMONTHDAY') r.bymonthday = v.split(',').map(s => parseInt(s, 10)).filter(n => n !== 0);
      else if (k === 'BYMONTH') r.bymonth = v.split(',').map(s => parseInt(s, 10)).filter(n => n >= 1 && n <= 12);
      else if (k === 'WKST') r.wkst = v.toUpperCase();
    }
    return /^(DAILY|WEEKLY|MONTHLY|YEARLY)$/.test(r.freq) ? r : null;
  }
  function icsFinishEvent(cur) {
    const start = icsDateTimeParts(cur.dtstart, cur.dtstartParams);
    if (!start) return null;
    const end = cur.dtend ? icsDateTimeParts(cur.dtend, cur.dtendParams) : null;
    const ev = {
      uid: cur.uid || ('ics-' + Math.random().toString(36).slice(2, 10)),
      summary: icsTitleText(cur.rawSummary) || '(제목 없음)',
      location: decodeICSText(cur.rawLocation || '').replace(/\s+/g, ' ').trim(),
      description: decodeICSText(cur.rawDescription || '').trim(),
      status: cur.status || 'CONFIRMED',
      start, end, allDay: start.allDay, spanDays: 1,
      rrule: cur.rruleRaw ? parseRRule(cur.rruleRaw) : null,
      exdates: [], recurrenceId: null
    };
    if (start.allDay) {
      /* 종일 일정의 DTEND;VALUE=DATE 는 '다음 날 0시' — 마지막 날은 -1일 한 날짜다 */
      let incl = start.date;
      if (end && end.date) incl = icsAddDate(end.date, -1);
      else if (cur.durationRaw) incl = icsAddDate(start.date, icsDurationDays(cur.durationRaw) - 1);
      if (incl < start.date) incl = start.date;
      ev.endDateIncl = incl;
      ev.spanDays = icsDateDiff(start.date, incl) + 1;
    }
    for (const ex of (cur.exdatesRaw || [])) {
      for (const v of String(ex.val).split(',')) {
        const p = icsDateTimeParts(v, ex.params);
        if (p) ev.exdates.push(icsStartToKst(p));
      }
    }
    if (cur.recurrenceIdRaw) {
      const rid = icsDateTimeParts(cur.recurrenceIdRaw, cur.recurrenceIdParams);
      if (rid) ev.recurrenceId = icsStartToKst(rid);
    }
    return ev;
  }
  function parseICSEvents(text) {
    const lines = unfoldICS(text);
    const events = [];
    let cur = null, nested = 0;
    for (const line of lines) {
      const t = line.trim();
      if (/^BEGIN:VEVENT$/i.test(t)) {
        cur = { uid: '', rawSummary: '', rawLocation: '', rawDescription: '', status: 'CONFIRMED',
                dtstart: '', dtstartParams: {}, dtend: '', dtendParams: {}, durationRaw: '',
                rruleRaw: '', exdatesRaw: [], recurrenceIdRaw: '', recurrenceIdParams: {} };
        nested = 0;
        continue;
      }
      if (/^END:VEVENT$/i.test(t)) {
        if (cur) { const ev = icsFinishEvent(cur); if (ev) events.push(ev); }
        cur = null; continue;
      }
      if (!cur) continue;
      if (/^BEGIN:/i.test(t)) { nested++; continue; }     // VALARM 같은 안쪽 블록
      if (/^END:/i.test(t)) { if (nested > 0) nested--; continue; }
      if (nested > 0) continue;
      const idx = line.indexOf(':');
      if (idx < 0) continue;
      const head = icsSplitHead(line.slice(0, idx));
      const val = line.slice(idx + 1);
      if (head.name === 'UID') cur.uid = val.trim();
      else if (head.name === 'SUMMARY') cur.rawSummary = val;
      else if (head.name === 'LOCATION') cur.rawLocation = val;
      else if (head.name === 'DESCRIPTION') cur.rawDescription = val;
      else if (head.name === 'STATUS') cur.status = val.trim().toUpperCase();
      else if (head.name === 'DTSTART') { cur.dtstart = val; cur.dtstartParams = head.params; }
      else if (head.name === 'DTEND') { cur.dtend = val; cur.dtendParams = head.params; }
      else if (head.name === 'DURATION') cur.durationRaw = val.trim();
      else if (head.name === 'RRULE') cur.rruleRaw = val.trim();
      else if (head.name === 'EXDATE') cur.exdatesRaw.push({ val, params: head.params });
      else if (head.name === 'RECURRENCE-ID') { cur.recurrenceIdRaw = val; cur.recurrenceIdParams = head.params; }
    }
    return events;
  }

  /* ── RRULE 반복 일정 펼치기 ── */
  function icsBydayInMonth(y, mo, token) {
    const m = String(token || '').toUpperCase().match(/^([+-]?\d+)?(SU|MO|TU|WE|TH|FR|SA)$/);
    if (!m) return [];
    const ord = m[1] ? parseInt(m[1], 10) : 0;
    const wd = ICS_WD[m[2]];
    const dim = icsDaysInMonth(y, mo);
    const days = [];
    for (let d = 1; d <= dim; d++) {
      if (new Date(Date.UTC(y, mo - 1, d)).getUTCDay() === wd) days.push(d);
    }
    if (!ord) return days;
    const idx = ord > 0 ? ord - 1 : days.length + ord;
    return (idx >= 0 && idx < days.length) ? [days[idx]] : [];
  }
  function icsWeekMsOf(ms, wkst) {
    const wd = new Date(ms).getUTCDay();
    return ms - ((wd - wkst + 7) % 7) * 86400000;
  }
  function icsLocalInstantMs(ev, ds, hh, mi, ss) {
    const a = String(ds).split('-').map(Number);
    if (ev.start.allDay) return Date.UTC(a[0], a[1] - 1, a[2]);
    if (ev.start.z) return Date.UTC(a[0], a[1] - 1, a[2], hh, mi, ss || 0);
    const tz = ev.start.tzid || '';
    if (!tz || /^(Asia\/Seoul|Asia\/Pyongyang|ROK)$/i.test(tz)) {
      return Date.UTC(a[0], a[1] - 1, a[2], hh, mi, ss || 0) - KST_OFFSET_MS;
    }
    return icsZonedToUtcMs(a[0], a[1], a[2], hh, mi, ss || 0, tz);
  }
  function icsUntilOk(ev, localDate) {
    const r = ev.rrule;
    if (!r || !r.untilRaw) return true;
    const p = icsDateTimeParts(r.untilRaw, {});
    if (!p) return true;
    if (ev.start.allDay || p.allDay) return localDate <= p.date;
    return icsLocalInstantMs(ev, localDate, ev.start.hh, ev.start.mi, 0) <= icsPartInstantMs(p);
  }
  /** 반복 일정이 그 이벤트 지역 달력에서 만들어 내는 날짜 목록 (fromDate~toDate) */
  function icsRecurDates(ev, fromDate, toDate) {
    const r = ev.rrule;
    if (!r) return [];
    const baseDate = ev.start.date;
    const baseMs = icsYmdMs(baseDate);
    const fromMs = icsYmdMs(fromDate), toMs = icsYmdMs(toDate);
    const interval = Math.max(1, r.interval || 1);
    const out = [];
    const skipAhead = !r.count;      // COUNT 가 있으면 처음부터 세야 하므로 건너뛰지 않는다
    if (r.freq === 'DAILY') {
      let ms = baseMs;
      if (skipAhead && ms < fromMs) ms += Math.ceil((fromMs - ms) / (86400000 * interval)) * 86400000 * interval;
      for (let i = 0; i < 20000 && ms <= toMs; i++, ms += 86400000 * interval) {
        if (r.count && i + 1 > r.count) break;
        const ds = icsMsYmd(ms);
        if (!icsUntilOk(ev, ds)) break;
        if (ms >= fromMs) out.push(ds);
      }
      return out;
    }
    if (r.freq === 'WEEKLY') {
      const wkst = ICS_WD[r.wkst] !== undefined ? ICS_WD[r.wkst] : 1;
      const baseWd = new Date(baseMs).getUTCDay();
      const days = (r.byday.length ? r.byday.map(t => ICS_WD[String(t).slice(-2)]) : [baseWd]).filter(n => n !== undefined);
      let ws = icsWeekMsOf(baseMs, wkst);
      if (skipAhead) {
        const fws = icsWeekMsOf(fromMs, wkst);
        if (ws < fws) ws += Math.ceil((fws - ws) / (7 * 86400000 * interval)) * 7 * 86400000 * interval;
      }
      let count = 0;
      for (let iter = 0; iter < 8000; iter++, ws += 7 * 86400000 * interval) {
        if (ws > toMs) break;
        if (ws + 6 * 86400000 < baseMs) continue;
        const cands = [];
        for (let i = 0; i < 7; i++) {
          const ms = ws + i * 86400000;
          if (ms < baseMs) continue;
          if (days.indexOf(new Date(ms).getUTCDay()) < 0) continue;
          cands.push(ms);
        }
        cands.sort((a, b) => a - b);
        for (const ms of cands) {
          count++;
          if (r.count && count > r.count) return out;
          const ds = icsMsYmd(ms);
          if (!icsUntilOk(ev, ds)) return out;
          if (ms >= fromMs && ms <= toMs) out.push(ds);
        }
      }
      return out;
    }
    if (r.freq === 'MONTHLY') {
      const baseY = +baseDate.slice(0, 4), baseM = +baseDate.slice(5, 7);
      let k = 0;
      if (skipAhead) {
        const fm = (+fromDate.slice(0, 4) * 12) + (+fromDate.slice(5, 7) - 1);
        const bm = (baseY * 12) + (baseM - 1);
        if (fm > bm) k = Math.floor((fm - bm) / interval) * interval;
      }
      let count = 0;
      for (let iter = 0; iter < 2400; iter++, k += interval) {
        const mm = icsAddMonths(baseY, baseM, k);
        if (Date.UTC(mm.y, mm.m - 1, 1) > toMs) break;
        if (r.bymonth.length && r.bymonth.indexOf(mm.m) < 0) continue;
        const dim = icsDaysInMonth(mm.y, mm.m);
        let days = [];
        if (r.bymonthday.length) {
          for (const md of r.bymonthday) {
            const d = md > 0 ? md : dim + md + 1;
            if (d >= 1 && d <= dim) days.push(d);
          }
        } else if (r.byday.length) {
          for (const tok of r.byday) days = days.concat(icsBydayInMonth(mm.y, mm.m, tok));
        } else {
          const bd = +baseDate.slice(8, 10);
          if (bd <= dim) days.push(bd);
        }
        days = days.filter((d, i, a) => a.indexOf(d) === i).sort((a, b) => a - b);
        for (const d of days) {
          const ms = Date.UTC(mm.y, mm.m - 1, d);
          if (ms < baseMs) continue;
          count++;
          if (r.count && count > r.count) return out;
          const ds = icsMsYmd(ms);
          if (!icsUntilOk(ev, ds)) return out;
          if (ms >= fromMs && ms <= toMs) out.push(ds);
        }
      }
      return out;
    }
    if (r.freq === 'YEARLY') {
      const baseY = +baseDate.slice(0, 4), baseM = +baseDate.slice(5, 7), baseD = +baseDate.slice(8, 10);
      let y = baseY;
      if (skipAhead) {
        const fy = +fromDate.slice(0, 4);
        if (y < fy) y += Math.floor((fy - y) / interval) * interval;
      }
      let count = 0;
      for (let iter = 0; iter < 400; iter++, y += interval) {
        if (Date.UTC(y, 0, 1) > toMs) break;
        const months = r.bymonth.length ? r.bymonth.slice().sort((a, b) => a - b) : [baseM];
        let cands = [];
        for (const mo of months) {
          const dim = icsDaysInMonth(y, mo);
          let days = [];
          if (r.bymonthday.length) {
            for (const md of r.bymonthday) { const d = md > 0 ? md : dim + md + 1; if (d >= 1 && d <= dim) days.push(d); }
          } else if (r.byday.length) {
            for (const tok of r.byday) days = days.concat(icsBydayInMonth(y, mo, tok));
          } else if (baseD <= dim) {
            days.push(baseD);
          }
          for (const d of days) cands.push(Date.UTC(y, mo - 1, d));
        }
        cands = cands.filter((v, i, a) => a.indexOf(v) === i).sort((a, b) => a - b);
        for (const ms of cands) {
          if (ms < baseMs) continue;
          count++;
          if (r.count && count > r.count) return out;
          const ds = icsMsYmd(ms);
          if (!icsUntilOk(ev, ds)) return out;
          if (ms >= fromMs && ms <= toMs) out.push(ds);
        }
      }
      return out;
    }
    return out;
  }

  /** 이벤트 목록 → 기간(rangeFrom~rangeTo, 한국 날짜) 안의 일정 목록.
      STATUS:CANCELLED 제외 · EXDATE 제외 · RECURRENCE-ID 변경 일정 반영 · 종일 일정 여러 날 펼침 */
  function expandICSEvents(events, rangeFrom, rangeTo) {
    const out = [];
    if (!rangeFrom || !rangeTo || rangeTo < rangeFrom) return out;
    const masters = [];
    const overrides = new Map();       // uid → Map(회차 키 → 이벤트)
    const occKey = ks => ks.date + (ks.allDay ? '' : ' ' + ks.time);
    for (const ev of (events || [])) {
      if (!ev || !ev.start) continue;
      if (ev.recurrenceId) {
        if (!ev.uid) continue;
        let m = overrides.get(ev.uid);
        if (!m) { m = new Map(); overrides.set(ev.uid, m); }
        m.set(occKey(ev.recurrenceId), ev);
        continue;
      }
      if (ev.status === 'CANCELLED') continue;
      masters.push(ev);
    }
    const fromPad = icsAddDate(rangeFrom, -2), toPad = icsAddDate(rangeTo, 2);
    const emit = (ev, date, time) => {
      if (date < rangeFrom || date > rangeTo) return;
      if (out.length >= ICS_MAX_EVENTS) return;
      out.push({ date, time: time || '', title: ev.summary, uid: ev.uid, allDay: !!ev.allDay });
    };
    const emitStart = (ev, ks) => {
      if (ev.allDay) {
        const span = Math.max(1, ev.spanDays || 1);
        for (let i = 0; i < span; i++) emit(ev, icsAddDate(ks.date, i), '');
      } else {
        emit(ev, ks.date, ks.time);
      }
    };
    const exHit = (ev, ks) => (ev.exdates || []).some(x => x && x.date === ks.date && (ev.allDay || x.allDay || x.time === ks.time));
    for (const ev of masters) {
      const ks = icsStartToKst(ev.start);
      if (!ks) continue;
      if (!ev.rrule) {
        if (!exHit(ev, ks)) emitStart(ev, ks);
        continue;
      }
      const dates = icsRecurDates(ev, fromPad, toPad);
      const ov = overrides.get(ev.uid) || null;
      for (const localDate of dates) {
        const kst = icsLocalDateToKstStart(ev, localDate);
        if (!kst) continue;
        if (exHit(ev, kst)) continue;
        if (ov && ov.has(occKey(kst))) continue;     // 그 회차는 RECURRENCE-ID 일정이 따로 대신한다
        emitStart(ev, kst);
      }
    }
    /* RECURRENCE-ID 로 따로 온 일정 (그 회차만 시간·제목을 바꾼 것) */
    for (const m of overrides.values()) {
      for (const ev of m.values()) {
        if (!ev.start || ev.status === 'CANCELLED') continue;
        const ks = icsStartToKst(ev.start);
        if (ks) emitStart(ev, ks);
      }
    }
    out.sort((a, b) => (a.date === b.date ? String(a.time || '').localeCompare(String(b.time || '')) : a.date.localeCompare(b.date)));
    return out;
  }

  /** 이벤트 목록 → 날짜별 일정 묶음 (같은 날 같은 시간·제목은 하나만) */
  function icsGroupOccurrences(occ) {
    const byDate = new Map();
    for (const o of occ) {
      const title = String(o.title || '').replace(/\s+/g, ' ').trim();
      if (!title) continue;
      const time = /^\d{2}:\d{2}$/.test(o.time || '') ? o.time : '';
      const key = time + '|' + title;
      let arr = byDate.get(o.date);
      if (!arr) { arr = []; byDate.set(o.date, arr); }
      if (arr.some(x => x.key === key)) continue;     // 한 번 불러온 안에서의 중복
      arr.push({ key, time, title });
    }
    return byDate;
  }
  /** 날짜별 일정을 다이어리 일정(day.schedules)에 합친다 — 이미 있는 (시간|제목)은 건너뛴다 */
  async function applyICSEvents(occ, src) {
    const byDate = icsGroupOccurrences(occ);
    let added = 0, daysChanged = 0, shiftSet = 0;
    for (const [dateStr, items] of byDate) {
      const day = await getDay(dateStr);
      const seen = new Set(day.schedules.map(s => (s.time || '') + '|' + String(s.title || '').replace(/\s+/g, ' ').trim()));
      let changed = false;
      for (const it of items) {
        if (seen.has(it.key)) continue;
        seen.add(it.key);
        day.schedules.push({ id: newId(), time: it.time, title: it.title, done: false, src: src || 'ics' });
        added++; changed = true;
      }
      if (!day.shift) {
        for (const it of items) {
          const sh = shiftFromTitle(it.title);
          if (sh) { day.shift = sh; shiftSet++; changed = true; break; }
        }
      }
      if (changed) { await putDay(day); daysChanged++; }
    }
    return { added, daysChanged, shiftSet, days: byDate.size };
  }
  function refreshAfterICS() {
    if (state.view === 'month') return renderMonth();
    return refreshCurrentView();
  }

  /* ── .ics 파일 가져오기 (기존 방식) ── */
  async function importICS(text) {
    const events = parseICSEvents(text);
    if (!events.length) { toast('.ics 파일에서 일정을 찾지 못했습니다', 3500); return; }
    /* 파일에 담긴 가장 이른 날 ~ (내년 말 또는 파일의 마지막 날) — 반복 일정이 끝없이 늘지 않게 */
    let minDate = '', maxDate = '';
    for (const ev of events) {
      const k = icsStartToKst(ev.start);
      if (!k) continue;
      if (!minDate || k.date < minDate) minDate = k.date;
      const last = ev.allDay ? icsAddDate(k.date, Math.max(1, ev.spanDays || 1) - 1) : k.date;
      if (!maxDate || last > maxDate) maxDate = last;
    }
    const year = new Date().getFullYear();
    const defTo = `${year + 1}-12-31`;
    const from = minDate || `${year}-01-01`;
    const to = maxDate > defTo ? maxDate : defTo;
    const occ = expandICSEvents(events, from, to);
    const byDate = icsGroupOccurrences(occ);
    const ok = await confirmDialog('.ics 가져오기', `${events.length}개 일정(${byDate.size}일)을 가져옵니다. 같은 날짜 기록에 일정을 더하고, 근무조가 비어 있으면 제목에서 자동으로 채웁니다.`);
    if (!ok) return;
    busy(true, '일정을 정리하는 중…');
    try {
      const res = await applyICSEvents(occ, 'ics');
      toast(`.ics 가져오기 완료 · 일정 ${res.added}개, 근무조 ${res.shiftSet}일`, 4000);
      const st = $('#icsState');
      if (st) st.textContent = `마지막 가져오기 · ${new Date().toLocaleString('ko-KR')} · 일정 ${res.added}개`;
      await refreshAfterICS();
    } catch (e) { toast('가져오기 실패: ' + e.message, 4000); }
    finally { busy(false); }
  }

  /* ── 구글 캘린더 비공개 주소(.ics URL)로 자동 불러오기 (v1.7.1) ──
     · 폰(Android): NurungjiBridge.http 로 직접 GET (네이티브 — CORS 없음)
     · PC(server.py): /api/ics 프록시 (urllib, http/https 만 · 10MB 제한)
     · 아이패드 웹: 브라우저가 직접 fetch — 구글 캘린더는 CORS 로 막으므로 막히면 안내 */
  function icsUrlValid(u) {
    const s = String(u || '').trim();
    return /^https?:\/\/[^\s]+$/i.test(s) && s.length <= 4096;
  }
  function icsRange() {
    const y = new Date().getFullYear();
    return { from: `${y}-01-01`, to: `${y + 1}-12-31` };
  }
  async function icsFetchText(url) {
    const u = String(url || '').trim();
    if (!u) throw new Error('구글 캘린더 비공개 주소를 먼저 넣어 주세요');
    if (!icsUrlValid(u)) throw new Error('https:// 로 시작하는 구글 캘린더 .ics 주소를 넣어 주세요');
    if (hasBridge) {
      const res = await netRequest('', 'GET', u, { Accept: 'text/calendar, text/plain, */*' });
      if (!(res.status >= 200 && res.status < 300)) throw new Error('주소를 읽지 못했습니다 (HTTP ' + res.status + ')');
      return res.body || '';
    }
    if (IS_PC) {
      let res;
      try {
        res = await fetch('/api/ics', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url: u }) });
      } catch (e) { throw new Error('PC 서버가 응답하지 않습니다'); }
      let j = null;
      try { j = await res.json(); } catch (e) { j = null; }
      if (!j) throw new Error('PC 서버가 응답하지 않습니다');
      if (j.error) throw new Error(j.error);
      if (!(j.status >= 200 && j.status < 300)) throw new Error('주소를 읽지 못했습니다 (HTTP ' + j.status + ')');
      return j.body || '';
    }
    /* 아이패드·웹 — 브라우저가 직접 부른다. 구글 캘린더는 CORS 를 막아 두어 대개 여기서 막힌다 */
    try {
      const res = await fetch(u, { method: 'GET' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return await res.text();
    } catch (e) {
      throw new Error(ICS_CORS_NOTE);
    }
  }
  function icsLastText() {
    if (!settings.icsUrl) return '아직 구글 캘린더 주소를 넣지 않았습니다';
    if (!settings.icsLastFetchAt) {
      return settings.icsLastError ? ('불러오기 실패 · ' + settings.icsLastError)
        : '주소가 저장되었습니다 — [지금 불러오기]를 누르면 일정을 가져옵니다';
    }
    const parts = [
      `마지막 불러오기 · ${new Date(settings.icsLastFetchAt).toLocaleString('ko-KR')}`,
      `불러온 일정 ${Number(settings.icsLastCount || 0)}개`,
      `새로 더한 일정 ${Number(settings.icsLastAdded || 0)}개`
    ];
    if (settings.icsLastError) parts.push('※ ' + settings.icsLastError);
    return parts.join(' · ');
  }
  function paintICS() {
    const card = $('#icsCard');
    const on = !!settings.icsUrl;
    const failed = !!settings.icsLastError;
    if (card) {
      card.classList.toggle('on', on && !failed);
      card.classList.toggle('expired', failed);
    }
    const st = $('#icsCardState'), sub = $('#icsCardSub');
    if (st) st.textContent = !on ? '연결 안 됨' : (failed ? '불러오기 실패' : (settings.icsLastFetchAt ? '연결됨' : '주소 저장됨'));
    if (sub) sub.textContent = on ? icsLastText() : '주소를 넣으면 구글 캘린더 일정을 자동으로 불러옵니다';
    const input = $('#icsUrl');
    if (input && document.activeElement !== input) input.value = settings.icsUrl || '';
    const note = $('#icsUrlState');
    if (note) note.textContent = icsLastText();
  }
  async function syncICSFromUrl(opts) {
    opts = opts || {};
    const url = String(opts.url != null ? opts.url : (settings.icsUrl || '')).trim();
    if (!url) {
      if (!opts.silent) toast('구글 캘린더 비공개 주소(.ics)를 먼저 넣어 주세요', 3200);
      return { ok: false, error: '주소 없음' };
    }
    if (!icsUrlValid(url)) {
      settings.icsLastError = 'https:// 로 시작하는 구글 캘린더 .ics 주소를 넣어 주세요';
      saveSettings(); paintICS();
      if (!opts.silent) toast(settings.icsLastError, 3600);
      return { ok: false, error: settings.icsLastError };
    }
    if (url !== settings.icsUrl) { settings.icsUrl = url; saveSettings(); }
    if (!opts.silent) busy(true, '구글 캘린더에서 일정을 불러오는 중…');
    try {
      const text = await icsFetchText(url);
      if (!/BEGIN:VCALENDAR/i.test(text)) throw new Error('.ics 형식이 아닙니다 — 구글 캘린더의 iCal 비공개 주소를 확인해 주세요');
      const events = parseICSEvents(text);
      const range = icsRange();
      const occ = expandICSEvents(events, range.from, range.to);
      const res = await applyICSEvents(occ, 'icsurl');
      settings.icsLastFetchAt = Date.now();
      settings.icsLastCount = occ.length;
      settings.icsLastAdded = res.added;
      settings.icsLastError = '';
      saveSettings();
      paintICS();
      if (!opts.silent) {
        toast(`구글 캘린더에서 일정 ${occ.length}개를 불러왔습니다 · 새로 ${res.added}개` +
          (res.shiftSet ? ` · 근무조 ${res.shiftSet}일` : ''), 4200);
      }
      await refreshAfterICS();
      return { ok: true, events: events.length, occurrences: occ.length, added: res.added, days: res.days, shiftSet: res.shiftSet };
    } catch (e) {
      settings.icsLastError = String((e && e.message) || e);
      saveSettings(); paintICS();
      if (!opts.silent) toast('캘린더 불러오기 실패: ' + settings.icsLastError, 4800);
      return { ok: false, error: settings.icsLastError };
    } finally { if (!opts.silent) busy(false); }
  }
  let icsAutoRunning = false;
  async function maybeAutoICSFetch() {
    if (icsAutoRunning || !settings.icsUrl) return;
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    const last = Number(settings.icsLastFetchAt || 0);
    if (last && (Date.now() - last) < ICS_REFRESH_MS) return;
    icsAutoRunning = true;
    try { await syncICSFromUrl({ silent: true }); } finally { icsAutoRunning = false; }
  }

  /* ---------------- 구글 드라이브 백업 ---------------- */
  async function driveBackup() {
    const key = driveKey();
    if (!(await ensureGoogle(key, SCOPE_DRIVE, '구글 드라이브'))) return;
    busy(true, '드라이브로 백업하는 중…');
    try {
      const data = await buildBackup();
      const json = JSON.stringify(data);
      const q = encodeURIComponent(`name = '${BACKUP_NAME}' and trashed = false`);
      const listUrl = `https://www.googleapis.com/drive/v3/files?q=${q}&fields=files(id,name,modifiedTime,size)&pageSize=10&orderBy=modifiedTime desc`;
      const lr = await netRequest(key, 'GET', listUrl, {});
      if (lr.status !== 200) throw new Error('목록 조회 실패 HTTP ' + lr.status);
      const found = (readJSON(lr.body) || {}).files || [];
      const boundary = 'nurungji' + Date.now().toString(36);
      let url, bodyText, method;
      if (found.length) {
        // 이미 백업 파일이 있으면 덮어쓴다 — 드라이브 v3 는 files.update(PATCH) 만 받는다 (v1.3.8)
        url = `https://www.googleapis.com/upload/drive/v3/files/${found[0].id}?uploadType=multipart&fields=id,name,modifiedTime,size`;
        bodyText = multipart(boundary, null, json, 'application/json');
        method = 'PATCH';
      } else {
        url = 'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,modifiedTime,size';
        bodyText = multipart(boundary, { name: BACKUP_NAME, mimeType: 'application/json' }, json, 'application/json');
        method = 'POST';
      }
      const res = await netUpload(key, url, { 'Content-Type': 'multipart/related; boundary=' + boundary }, bodyText, method);
      if (res.status !== 200 && res.status !== 201) throw new Error('업로드 실패 HTTP ' + res.status + ' ' + (res.body || '').slice(0, 200));
      settings.lastBackupAt = Date.now();
      saveSettings();
      updateSyncLabels();
      const kb = (json.length / 1024).toFixed(0);
      $('#driveState').textContent = `마지막 백업 · ${new Date().toLocaleString('ko-KR')} · ${data.days.length}일 · ${kb}KB`;
      toast(`드라이브 백업 완료 (${data.days.length}일, ${kb}KB)`, 3500);
    } catch (e) {
      toast('드라이브 백업 실패: ' + e.message, 4500);
    } finally { busy(false); }
  }
  function multipart(boundary, meta, content, contentType) {
    let s = '';
    if (meta) {
      s += `--${boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify(meta)}\r\n`;
    }
    s += `--${boundary}\r\nContent-Type: ${contentType}; charset=UTF-8\r\n\r\n${content}\r\n--${boundary}--`;
    return s;
  }
  async function driveRestore() {
    const key = driveKey();
    if (!(await ensureGoogle(key, SCOPE_DRIVE, '구글 드라이브'))) return;
    busy(true, '드라이브에서 백업을 찾는 중…');
    try {
      const q = encodeURIComponent(`name = '${BACKUP_NAME}' and trashed = false`);
      const listUrl = `https://www.googleapis.com/drive/v3/files?q=${q}&fields=files(id,name,modifiedTime,size)&pageSize=10&orderBy=modifiedTime desc`;
      const lr = await netRequest(key, 'GET', listUrl, {});
      if (lr.status !== 200) throw new Error('목록 조회 실패 HTTP ' + lr.status);
      const files = (readJSON(lr.body) || {}).files || [];
      if (!files.length) { toast('드라이브에 백업 파일이 없습니다'); busy(false); return; }
      const f = files[0];
      const ok = await confirmDialog('드라이브에서 복원', `${f.name} (${new Date(f.modifiedTime).toLocaleString('ko-KR')}, ${(f.size / 1024).toFixed(0)}KB) 을 가져옵니다. 같은 날짜 기록은 합쳐집니다.`);
      if (!ok) { busy(false); return; }
      busy(true, '백업을 내려받는 중…');
      const res = await netDownloadText(key, `https://www.googleapis.com/drive/v3/files/${f.id}?alt=media`, {});
      if (res.status !== 200) throw new Error('다운로드 실패 HTTP ' + res.status);
      const obj = readJSON(res.body);
      if (!obj || !obj.days) throw new Error('백업 파일 형식이 아닙니다');
      busy(true, '복원하는 중…');
      const r = await applyBackup(obj, 'merge');
      toast(`복원 완료 · ${r.days}일 · 사진 ${r.photos}장 · 월별 메모 ${r.memos || 0}달`, 4000);
      await refreshCurrentView();
    } catch (e) {
      toast('복원 실패: ' + e.message, 4500);
    } finally { busy(false); }
  }

  /* ---------------- 설정 창 ---------------- */
  async function fillYearOptions() {
    const sel = $('#pdfYear');
    if (!sel) return;
    const now = new Date();
    let current = now.getFullYear();
    if (state.view === 'memo') current = memoYearMonth(state.memoMonth).year;
    else if (state.view === 'day' && state.day) current = parseYmd(state.day).getFullYear();
    else if (state.view === 'week' && state.weekStart) current = state.weekStart.getFullYear();
    const years = new Set([current, now.getFullYear(), current - 1, current + 1]);
    (await getAllDays()).forEach(d => { const y = Number(String(d.date).slice(0, 4)); if (y) years.add(y); });
    const list = Array.from(years).filter(y => y > 1990 && y < 2100).sort();
    sel.innerHTML = list.map(y => `<option value="${y}"${y === current ? ' selected' : ''}>${y}년</option>`).join('');
    setYearPdfNote(Number(sel.value) || current);
    fillMonthOptions(list, current);
  }
  /** 한 달 PDF — 연도·달 고르기 */
  function fillMonthOptions(years, currentYear) {
    const ys = $('#pdfMonthYear');
    const ms = $('#pdfMonth');
    if (!ys || !ms) return;
    ys.innerHTML = years.map(y => `<option value="${y}"${y === currentYear ? ' selected' : ''}>${y}년</option>`).join('');
    const pick = state.pdfMonth || currentMonthOfView();
    state.pdfMonth = pick;
    ms.innerHTML = Array.from({ length: 12 }, (_, i) => i + 1)
      .map(m => `<option value="${m}"${m === pick ? ' selected' : ''}>${m}월</option>`).join('');
    paintMonthPdfNote();
  }
  /** 지금 보고 있는 화면이 가리키는 달 */
  function currentMonthOfView() {
    if (state.view === 'month') return monthFirstOf(state.monthFirst).getMonth() + 1;
    if (state.view === 'memo') return memoYearMonth(state.memoMonth).month;
    if (state.view === 'week' && state.weekStart) return addDays(state.weekStart, 4).getMonth() + 1;
    if (state.view === 'day' && state.day) return parseYmd(state.day).getMonth() + 1;
    return new Date().getMonth() + 1;
  }
  function monthPdfPair() {
    const y = Number(($('#pdfMonthYear') || {}).value) || new Date().getFullYear();
    const m = Number(($('#pdfMonth') || {}).value) || new Date().getMonth() + 1;
    return { year: y, month: m };
  }
  function paintMonthPdfNote() {
    const note = $('#pdfMonthNote');
    if (!note) return;
    const pair = monthPdfPair();
    const weeks = weeksOfYear(pair.year).filter(w => weekMonthOf(w.start) === pair.month);
    note.textContent = `${pair.year}년 ${pair.month}월은 주간 ${weeks.length}장 + ${pair.month}월 메모 1장 = ` +
      `${weeks.length + 1}장입니다 · 가로 A4 · 사진은 종이 다이어리에서 맞춘 자리·크기 그대로`;
  }
  function openSettings() {
    $('#calClientId').value = settings.calClientId || '';
    $('#driveClientId').value = settings.driveClientId || '';
    $('#clientSecret').value = settings.clientSecret || '';
    $('#settingsModal').classList.remove('hidden');
    paintGoogle();
    updateSyncLabels();
    paintAccMode();
    paintPhotoSaveMode();
    paintDayFields();
    paintWeatherPlace();
    paintICS();
    refreshGoogleState();
    fillYearOptions().catch(() => { /* 목록을 채우지 못해도 창은 열린다 */ });
  }
  function closeSettings() { $('#settingsModal').classList.add('hidden'); }
  function paintAccMode() {
    const mode = settings.accountMode || 'auto';
    $$('#accModeSeg .seg-btn').forEach(b => b.classList.toggle('on', b.dataset.mode === mode));
    const note = $('#accModeNote');
    if (note) {
      note.textContent = mode === 'off'
        ? '계좌 현황 칸을 모든 날에서 숨겼습니다. 적어 둔 내용은 그대로 저장되어 있습니다.'
        : mode === 'always'
          ? '주말·공휴일에도 계좌 현황 칸을 항상 보입니다.'
          : '평일 장 열리는 날에만 보입니다. 주말·공휴일·휴장일에는 자동으로 숨겨집니다.';
    }
    const todayState = marketState(todayStr(), null);
    if (note && mode === 'auto') {
      note.textContent += ` (오늘: ${todayState.open ? '장 열리는 날' : todayState.reason})`;
    }
  }
  async function updateSyncLabels() {
    const on = !!settings.googleNative;
    const who = settings.googleEmail || '구글 계정';
    $('#driveState').textContent = settings.lastBackupAt
      ? `마지막 백업 · ${new Date(settings.lastBackupAt).toLocaleString('ko-KR')}`
      : (on ? `${who} · 아직 백업한 적 없음`
        : (hasBridge ? '연결 안 됨 · 위에서 구글 계정을 연결하세요' : '미리보기 모드에서는 파일 백업만 지원'));
    $('#calState').textContent = settings.lastSyncAt
      ? `마지막 동기화 · ${new Date(settings.lastSyncAt).toLocaleString('ko-KR')}`
      : (on ? `${who} · 캘린더 동기화 준비됨`
        : (hasBridge ? '연결 안 됨' : '미리보기 모드에서는 .ics 가져오기를 이용하세요'));
    $('#exportInfo').textContent = settings.lastExportAt
      ? `마지막 파일 백업 · ${new Date(settings.lastExportAt).toLocaleString('ko-KR')}`
      : '아직 내보낸 적 없음';
    $('#appInfo').textContent = IS_WEBAPP
      ? `버전 ${APP_VERSION} · 아이패드·웹 (홈 화면에 추가해 앱처럼) · 기록은 이 브라우저 안에 저장됩니다`
      : `버전 ${APP_VERSION} · ${hasBridge ? 'Android 앱' : IS_PC ? 'Windows PC' : '웹 미리보기'} · 기록은 기기 안 IndexedDB에만 저장됩니다`;
  }

  /* ============================================================
     자동 업데이트 (v1.5.5)
     — 앱을 열 때 조용히 한 번, 설정 화면에서는 [업데이트 확인] 으로 직접.
       Windows PC  : server.py 가 릴리즈의 Setup.exe/zip 을 받아 조용히 덮어 설치
       Android    : 네이티브가 APK 를 받아 시스템 설치 화면을 연다(데이터·서명 유지)
       아이패드 웹 : 서비스 워커가 이미 새 판을 받아 두면 '새로고침' 배너 (v1.5.4 그대로)
     ============================================================ */
  const UPDATE_REPO = 'ju78young/Diary';
  const UPDATE_API = `https://api.github.com/repos/${UPDATE_REPO}/releases/latest`;
  const UPDATE_DISMISS_KEY = 'nurungji.update.dismissed';
  const updateState = { info: null, busy: false, dismissed: '', progress: null, done: false, started: false,
    apkId: '', reopen: false, installMsg: '' };
  const updatePending = new Map();
  let updateSeq = 0;
  let updateBanner = null;
  let updatePollTimer = 0;

  function parseVer(text) {
    return String(text || '').match(/\d+/g)?.map(Number).slice(0, 4) || [];
  }
  function verNewer(a, b) {
    const x = parseVer(a), y = parseVer(b);
    if (!x.length || !y.length) return false;
    const n = Math.max(x.length, y.length);
    while (x.length < n) x.push(0);
    while (y.length < n) y.push(0);
    for (let i = 0; i < n; i++) if (x[i] !== y[i]) return x[i] > y[i];
    return false;
  }
  function updateStatus(text, cls) {
    const el = $('#updateState');
    if (!el) return;
    el.textContent = text || '';
    el.className = 'update-state' + (cls ? ' ' + cls : '');
  }
  function updatePlatformLabel() {
    return hasBridge ? 'Android 앱' : IS_PC ? 'Windows PC' : '아이패드·웹';
  }
  function updateReleaseNote(info) {
    return String((info && (info.name || info.tag)) || '').replace(/\s+/g, ' ').trim();
  }

  /* ----- 배너 ----- */
  function ensureUpdateBanner() {
    if (updateBanner && updateBanner.isConnected) return updateBanner;
    updateBanner = document.createElement('div');
    updateBanner.className = 'app-update';
    updateBanner.setAttribute('role', 'status');
    updateBanner.innerHTML = '<span class="au-text"></span>' +
      '<span class="au-progress" hidden><i></i></span>' +
      '<button type="button" class="au-btn"></button>' +
      '<button type="button" class="au-x" aria-label="닫기">✕</button>';
    updateBanner.querySelector('.au-btn').addEventListener('click', () => {
      startUpdate().catch(e => updateStatus('업데이트를 시작하지 못했습니다 — ' + e.message, 'err'));
    });
    updateBanner.querySelector('.au-x').addEventListener('click', () => {
      if (updateState.info && updateState.info.latest) {
        updateState.dismissed = updateState.info.latest;
        try { localStorage.setItem(UPDATE_DISMISS_KEY, updateState.dismissed); } catch (e) { /* 무시 */ }
      }
      hideUpdateBanner();
    });
    document.body.appendChild(updateBanner);
    return updateBanner;
  }
  function setBanner(text, btn, opts) {
    const b = ensureUpdateBanner();
    b.classList.remove('hidden');
    b.querySelector('.au-text').textContent = text || '';
    const button = b.querySelector('.au-btn');
    button.textContent = btn || '업데이트';
    button.hidden = !btn;
    button.disabled = !!(opts && opts.disabled);
    const prog = b.querySelector('.au-progress');
    const pct = opts && typeof opts.pct === 'number' ? Math.max(0, Math.min(100, opts.pct)) : null;
    prog.hidden = pct === null;
    if (pct !== null) prog.querySelector('i').style.width = pct + '%';
    b.querySelector('.au-x').hidden = !!(opts && opts.lock);
    b.classList.toggle('au-error', !!(opts && opts.error));
    return b;
  }
  function hideUpdateBanner() {
    if (updateBanner && updateBanner.parentNode) updateBanner.parentNode.removeChild(updateBanner);
    updateBanner = null;
  }
  function showUpdateAvailable(info) {
    updateState.info = info;
    updateState.done = false;
    // 이미 내려받기·설치를 시작했으면 진행 안내를 덮어쓰지 않는다
    if (updateState.started) return;
    if (updateState.dismissed === info.latest) return;
    setBanner(`새 버전 v${info.latest}`, '업데이트');
  }

  /* ----- 확인 ----- */
  function bridgeUpdateCall(fn, timeout, id) {
    return new Promise((resolve, reject) => {
      id = id || ('up' + (++updateSeq));
      updatePending.set(id, { resolve, reject });
      try { fn(id); } catch (e) { updatePending.delete(id); reject(e); }
      setTimeout(() => {
        if (updatePending.has(id)) { updatePending.delete(id); reject(new Error('응답 시간 초과')); }
      }, timeout || 180000);
    });
  }
  async function checkForUpdate(opts) {
    const silent = !!(opts && opts.silent);
    if (updateState.busy) return updateState.info;
    updateState.busy = true;
    const btn = $('#updateCheckBtn');
    if (btn) btn.disabled = true;
    if (!silent) updateStatus('최신 버전을 확인하는 중…');
    try {
      let info = null;
      if (IS_WEBAPP) {
        info = { platform: 'web', current: APP_VERSION, latest: APP_VERSION, newer: false };
        const reg = ('serviceWorker' in navigator) ? await navigator.serviceWorker.getRegistration() : null;
        if (reg) {
          try { await reg.update(); } catch (e) { /* 오프라인 */ }
          if (reg.waiting) {
            // 이미 새 판이 받아져 기다리는 중 — 새로고침 배너를 띄운다
            if (window.NurungjiSync && NurungjiSync.sw) NurungjiSync.sw.showBanner();
            if (!silent) updateStatus('새 버전이 준비되었습니다 — 위쪽 [새로고침]을 눌러 주세요', 'new');
            updateState.busy = false; if (btn) btn.disabled = false;
            return info;
          }
        }
        if (!silent) updateStatus(silent ? '' : '홈 화면 앱은 새 버전이 나오면 다음에 열 때 자동으로 바뀝니다.');
        updateState.busy = false; if (btn) btn.disabled = false;
        return info;
      }
      const raw = hasBridge
        ? await bridgeUpdateCall(id => Bridge.updateCheck(id))
        : await (await fetch('/api/update/check', { cache: 'no-store' })).json();
      info = typeof raw === 'string' ? JSON.parse(raw) : raw;
      if (info && info.ok === false) throw new Error(info.error || '업데이트를 확인하지 못했습니다');
      info.current = info.current || APP_VERSION;
      info.newer = (typeof info.newer === 'boolean') ? info.newer : verNewer(info.latest, info.current);
      updateState.info = info;
      if (info.newer && info.asset) {
        showUpdateAvailable(info);
        if (!silent) updateStatus(`새 버전 v${info.latest}이 있습니다 — [업데이트]를 누르면 내려받아 설치합니다.`, 'new');
      } else if (info.newer) {
        if (!silent) updateStatus(`새 버전 v${info.latest}이 있지만 이 기기에 맞는 파일을 찾지 못했습니다.`, 'err');
      } else {
        if (!silent) updateStatus(`지금 최신 버전입니다 (v${info.current}).`);
      }
      return info;
    } catch (e) {
      if (!silent) {
        const why = String((e && e.message) || '');
        updateStatus(/403|429|rate limit|한도/i.test(why)
          ? 'GitHub 가 잠시 요청을 막았습니다 (요청 한도) — 몇 분 뒤 다시 눌러 주세요.'
          : '인터넷에 연결되지 않았거나 GitHub에 닿지 못했습니다 — 잠시 뒤 다시 눌러 주세요.', 'err');
      }
      return null;
    } finally {
      updateState.busy = false;
      if (btn) btn.disabled = false;
    }
  }

  /* ----- 설치 ----- */
  function percentOf(got, total) {
    if (!total) return null;
    return Math.round((Number(got) || 0) * 100 / Number(total));
  }
  async function startUpdate() {
    // 이미 받아 둔 APK 가 있으면 다시 내려받지 않고 설치 화면만 다시 연다 (v1.6.0)
    if (updateState.reopen && updateState.apkId && isAndroidUpdate()) {
      updateState.reopen = false;
      updateStatus('설치 화면을 다시 여는 중…');
      try { Bridge.updateInstall(updateState.apkId); } catch (e) { /* 아래 안내로 */ }
      return;
    }
    const info = updateState.info;
    if (!info || !info.newer || !info.asset) {
      await checkForUpdate({ silent: false });
      return;
    }
    if (updateState.done) return;
    updateState.started = true;
    if (isAndroidUpdate()) {
      await startAndroidUpdate(info);
      return;
    }
    if (IS_PC) {
      await startPcUpdate(info);
      return;
    }
    // 웹 — 새 서비스 워커가 기다리면 새로고침
    if (window.NurungjiSync && NurungjiSync.sw) NurungjiSync.sw.activate();
  }
  function isAndroidUpdate() { return hasBridge && typeof Bridge.updateDownload === 'function'; }

  function keepSyncSecret() {
    // 개인용 APK 에 박아 둔 구글 보안 비밀은 공개 APK 로 덮어설치하면 기본값이 비어 버린다.
    // 지금 쓰는 값을 설정(localStorage)에 적어 두어 업데이트 뒤에도 동기화가 이어지게 한다.
    try {
      const ns = window.NurungjiSync;
      if (!ns || typeof ns.baked !== 'function') return;
      const baked = ns.baked();
      const cur = (typeof ns.settings === 'function') ? ns.settings() : null;
      if (baked && baked.clientSecret && cur && !cur.clientSecret) {
        ns.setClient(baked.clientId || '', baked.clientSecret);
      }
    } catch (e) { /* 무시 */ }
  }

  async function startAndroidUpdate(info) {
    keepSyncSecret();
    const id = 'up' + (++updateSeq);
    updateState.apkId = id;
    updateState.reopen = false;
    setBanner(`v${info.latest} 내려받는 중…`, '', { pct: 0, lock: true });
    updateStatus(`새 버전 v${info.latest} 내려받는 중… (설치 화면이 곧 열립니다)`);
    try {
      const res = await bridgeUpdateCall(rid =>
        Bridge.updateDownload(rid, info.asset.url, info.asset.name, Number(info.asset.size) || 0, info.asset.sha256 || ''),
        600000, id);
      if (!res || !res.ok) throw new Error((res && res.error) || '내려받지 못했습니다');
      updateState.done = true;
      updateState.reopen = true;                 // 다음에 누르면 내려받지 않고 설치 화면만 다시 연다
      // 설치 권한 안내(onInstall)가 먼저 도착했으면 그 안내를 덮어쓰지 않는다
      if (updateState.installMsg === 'permission') return;
      setBanner(`설치 화면에서 [업데이트]를 눌러 주세요`, '설치 화면 다시 열기');
      updateStatus('설치 화면이 열렸습니다 — [업데이트]를 누르면 기록 그대로 새 버전이 됩니다.', 'new');
    } catch (e) {
      updateState.started = false;
      setBanner('업데이트를 마치지 못했어요', '다시 시도', { error: true });
      updateStatus('업데이트 실패 — ' + e.message, 'err');
    }
  }

  async function startPcUpdate(info) {
    setBanner(`v${info.latest} 내려받는 중…`, '', { pct: 0, lock: true });
    updateStatus(`새 버전 v${info.latest} 내려받는 중…`);
    let res;
    try {
      res = await (await fetch('/api/update/apply', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: info.asset.url, size: info.asset.size, sha256: info.asset.sha256 || '' })
      })).json();
    } catch (e) {
      res = { ok: false, error: e.message };
    }
    if (!res || !res.ok) {
      updateState.started = false;
      setBanner('업데이트를 시작하지 못했어요', '다시 시도', { error: true });
      updateStatus('업데이트 실패 — ' + ((res && res.error) || '알 수 없는 오류'), 'err');
      return;
    }
    clearTimeout(updatePollTimer);
    let misses = 0;
    const poll = async () => {
      let st = null;
      try { st = await (await fetch('/api/update/status', { cache: 'no-store' })).json(); misses = 0; } catch (e) { /* 잠깐 끊김 */ }
      if (!st) {
        misses++;
        if (misses >= 8) {   // 서버가 이미 끝나고 다이어리가 다시 열리는 중
          updateState.done = true;
          setBanner('다시 열리는 중…', '', { lock: true });
          updateStatus('다이어리가 다시 열리고 있습니다. 잠시만 기다려 주세요.', 'new');
          return;
        }
        updatePollTimer = setTimeout(poll, 900); return;
      }
      if (st.stage === 'error') {
        updateState.started = false;
        setBanner('업데이트를 마치지 못했어요', '다시 시도', { error: true });
        updateStatus('업데이트 실패 — ' + (st.error || '알 수 없는 오류'), 'err');
        return;
      }
      if (st.stage === 'download') {
        const p = percentOf(st.got, st.total);
        setBanner(`v${info.latest} 내려받는 중…` + (p === null ? '' : ` ${p}%`), '', { pct: p, lock: true });
        updateStatus(`새 버전 v${info.latest} 내려받는 중…` + (p === null ? '' : ` ${p}%`));
      } else if (st.stage === 'verify') {
        setBanner(`파일 확인 중…`, '', { pct: 100, lock: true });
        updateStatus('내려받은 파일의 크기·SHA-256 을 확인하는 중…');
      } else if (st.stage === 'apply' || st.stage === 'done') {
        updateState.done = true;
        setBanner('바꾸는 중… 곧 다시 열립니다', '', { pct: 100, lock: true });
        updateStatus('설치를 마치면 다이어리가 스스로 다시 열립니다. 잠시만 기다려 주세요.', 'new');
        return;
      }
      updatePollTimer = setTimeout(poll, 700);
    };
    updatePollTimer = setTimeout(poll, 500);
  }

  /* ----- 네이티브 콜백 (안드로이드) ----- */
  window.NurungjiUpdate = {
    onCheck(id, json) {
      const p = updatePending.get(id);
      if (!p) return;
      updatePending.delete(id);
      try { p.resolve(typeof json === 'string' ? JSON.parse(json) : json); }
      catch (e) { p.reject(new Error('업데이트 정보를 읽지 못했습니다')); }
    },
    onProgress(id, got, total) {
      const pct = percentOf(got, total);
      const text = `내려받는 중…` + (pct === null ? ' ' + Math.round((Number(got) || 0) / 1048576) + 'MB' : ` ${pct}%`);
      setBanner(text, '', { pct: pct, lock: true });
      updateStatus(text);
    },
    onReady(id, ok, message) {
      const p = updatePending.get(id);
      if (!p) return;
      updatePending.delete(id);
      if (ok) p.resolve({ ok: true });
      else p.reject(new Error(message || '설치 파일을 준비하지 못했습니다'));
    },
    onInstall(id, ok, message) {
      if (ok) {
        updateState.installMsg = '';
        updateState.reopen = true;
        updateStatus('설치 화면에서 [업데이트]를 누르면 끝납니다.', 'new');
        setBanner('설치 화면에서 [업데이트]를 눌러 주세요', '설치 화면 다시 열기');
        return;
      }
      if (message === 'permission') {
        // 권한을 허용하고 돌아오면, 다시 내려받지 않고 설치 화면만 열 수 있게 단추를 준다 (v1.6.0)
        updateState.installMsg = 'permission';
        updateState.started = false;
        updateState.reopen = !!updateState.apkId;
        setBanner('설정에서 [알 수 없는 앱 설치]를 허용한 뒤 다시 눌러 주세요', '설치 화면 열기', { error: true });
        updateStatus('설정에서 이 앱의 [알 수 없는 앱 설치]를 허용한 뒤 [설치 화면 열기]를 눌러 주세요.', 'err');
        return;
      }
      updateStatus('설치 화면을 열지 못했습니다 — ' + (message || ''), 'err');
    }
  };

  /* 앱을 열면 조용히 한 번 확인한다 — 오프라인이면 그냥 넘어간다 */
  function autoCheckUpdate() {
    try { updateState.dismissed = localStorage.getItem(UPDATE_DISMISS_KEY) || ''; } catch (e) { /* 무시 */ }
    if (IS_WEBAPP) return;
    setTimeout(() => { checkForUpdate({ silent: true }).catch(() => { /* 조용히 */ }); }, 4500);
  }

  /* ---------------- 이벤트 연결 ---------------- */
  function bind() {
    $('#navPrev').addEventListener('click', navPrev);
    $('#navNext').addEventListener('click', navNext);
    $('#todayBtn').addEventListener('click', goToday);
    // 종이 다이어리 — 어느 화면에서든 주간 탭의 굿노트형 다이어리 보기로 바로
    $('#diaryBtn').addEventListener('click', async () => {
      state.weekMode = 'diary';
      state.diaryPage = 'week';        // 종이 다이어리 버튼은 늘 주간 장부터
      paintWeekMode();
      await setView('week', { silent: state.view === 'week' });
      const sc = $('#wdScroll');
      if (sc) sc.scrollTop = 0;
      toast('종이 다이어리 보기 · ' + weekTitleOf(state.weekStart), 2600);
    });
    // PDF 저장은 [백업] 화면 안에서 한다 (상단 버튼은 종이 다이어리로 바뀌었다)
    $('#pdfHere').addEventListener('click', () => { closeSettings(); setTimeout(savePdf, 250); });
    $('#pdfYear').addEventListener('change', () => setYearPdfNote(Number($('#pdfYear').value)));
    $('#pdfYearBtn').addEventListener('click', () => printYearDiary(Number($('#pdfYear').value)));
    $('#pdfMonthBtn').addEventListener('click', () => {
      const pair = monthPdfPair();
      state.pdfMonth = pair.month;
      printMonthDiary(pair.year, pair.month);
    });
    ['#pdfMonthYear', '#pdfMonth'].forEach(id => {
      const el = $(id);
      if (el) el.addEventListener('change', () => {
        const p = monthPdfPair();
        state.pdfMonth = p.month;
        paintMonthPdfNote();
      });
    });
    $('#dayFieldsReset').addEventListener('click', () => {
      resetDayFields();
      const note = $('#dayFieldsNote');
      if (note) note.textContent = '모든 항목을 보입니다 (기본값)';
      refreshAfterFieldChange();
      toast('일간 항목을 모두 보이게 되돌렸습니다', 2400);
    });
    /* ⇅ 일간 화면 카드 순서 바꾸기 (v1.7.2) — 일간 화면의 [순서 변경] 단추와 설정의 [카드 순서 바꾸기]가 같은 창을 연다 */
    const openDayOrder = () => { paintDayOrderPanel(); $('#dayOrderModal').classList.remove('hidden'); };
    const closeDayOrder = () => { $('#dayOrderModal').classList.add('hidden'); };
    const doOpen1 = $('#dayOrderBtn');
    if (doOpen1) doOpen1.addEventListener('click', openDayOrder);
    const doOpen2 = $('#dayOrderOpen');
    if (doOpen2) doOpen2.addEventListener('click', openDayOrder);
    const doDone = $('#dayOrderDone');
    if (doDone) doDone.addEventListener('click', closeDayOrder);
    const doClose = $('#dayOrderClose');
    if (doClose) doClose.addEventListener('click', closeDayOrder);
    const doReset = $('#dayOrderReset');
    if (doReset) doReset.addEventListener('click', () => {
      resetDayOrder();
      toast('일간 카드 순서를 기본값으로 되돌렸습니다', 2200);
    });
    const doModal = $('#dayOrderModal');
    if (doModal) doModal.addEventListener('click', e => { if (e.target.id === 'dayOrderModal') closeDayOrder(); });
    $('#settingsBtn').addEventListener('click', openSettings);
    // v1.5.5 — 설정 [업데이트 확인]
    const updBtn = $('#updateCheckBtn');
    if (updBtn) updBtn.addEventListener('click', () => { checkForUpdate({ silent: false }); });
    /* 🔍 내용 검색 (v1.3.1) — 상단 검색 버튼으로 시트를 열고, 글자를 칠 때마다 찾는다 */
    $('#searchBtn').addEventListener('click', openSearch);
    const searchInputEl = $('#searchInput');
    let searchTimer = 0;
    searchInputEl.addEventListener('input', () => {
      searchState.q = searchInputEl.value;
      syncSearchClear();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { runSearch(); }, 160);
    });
    searchInputEl.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); clearTimeout(searchTimer); runSearch(); }
    });
    $('#searchClear').addEventListener('click', () => {
      searchInputEl.value = '';
      searchState.q = '';
      syncSearchClear();
      runSearch();
      try { searchInputEl.focus(); } catch (e) { /* 무시 */ }
    });
    $$('#searchScope .seg-btn').forEach(b => b.addEventListener('click', () => {
      searchState.scope = b.dataset.scope || 'all';
      $$('#searchScope .seg-btn').forEach(x => {
        x.classList.toggle('on', x === b);
        x.setAttribute('aria-selected', x === b ? 'true' : 'false');
      });
      runSearch();
    }));
    $('#searchModal').addEventListener('click', e => { if (e.target.id === 'searchModal') closeSearch(); });
    $('#searchYear').addEventListener('change', () => {
      searchState.year = $('#searchYear').value || String(viewYear());
      runSearch();
    });
    // 주간 보기 방식 — 다이어리 보기(기본) ↔ 목록 보기
    $$('#weekModeSeg .seg-btn').forEach(b => b.addEventListener('click', async () => {
      const mode = b.dataset.weekmode === 'list' ? 'list' : 'diary';
      if (state.weekMode === mode) return;
      state.weekMode = mode;
      paintWeekMode();
      if (state.view === 'week') await setView('week', { silent: true });
    }));
    $('#wzIn').addEventListener('click', () => stepWeekZoom(1));
    $('#wzOut').addEventListener('click', () => stepWeekZoom(-1));
    // 사진 배치 — 토글·크기 버튼
    $('#wzPhoto').addEventListener('click', async () => {
      if (!(state.view === 'week' && state.weekMode === 'diary')) {
        state.weekMode = 'diary';
        paintWeekMode();
        await setView('week', { silent: true });
      }
      setPhotoMode(!state.photoMode);
    });
    // ✍️ 필기 모드 (v1.5.8) — 주간 종이 위에 바로 그리는 모드 (팝업 없음)
    const wzPen = $('#wzPen');
    if (wzPen) wzPen.addEventListener('click', async () => {
      if (!(state.view === 'week' && state.weekMode === 'diary')) {
        state.weekMode = 'diary';
        paintWeekMode();
        await setView('week', { silent: true });
      }
      setPenMode(!state.penMode);
    });
    // 필기 도구 막대 — 펜·형광펜·지우개·색·굵기·되돌리기·펜슬만·완료
    {
      $$('#wdPenBar .wdp-tool').forEach(b => b.addEventListener('click', () => {
        penInk.tool = b.dataset.pentool;
        paintPenBar();
      }));
      $$('#wdPenBar .wdp-color').forEach(b => b.addEventListener('click', () => {
        penInk.color = b.dataset.pencolor;
        if (penInk.tool === 'er') penInk.tool = 'pen';
        paintPenBar();
      }));
      $$('#wdPenBar .wdp-size').forEach(b => b.addEventListener('click', () => {
        penInk.size = Number(b.dataset.pensize) || 1;
        paintPenBar();
      }));
      const wdpUndo = $('#wdpUndo');
      if (wdpUndo) wdpUndo.addEventListener('click', () => { undoInk().catch(() => { /* 저장 실패는 토스트로 */ }); });
      const wdpPencil = $('#wdpPencil');
      if (wdpPencil) wdpPencil.addEventListener('click', toggleInkPencilOnly);
      const wdpDone = $('#wdpDone');
      if (wdpDone) wdpDone.addEventListener('click', () => setPenMode(false));
    }
    // 손글씨 판 — 도구·색·굵기·되돌리기·저장
    {
      const dpCv = $('#dpCanvas');
      $$('#dpTools .dp-tool').forEach(b => b.addEventListener('click', () => {
        penPad.tool = b.dataset.tool;
        paintPadTools();
      }));
      $$('#dpColors .dp-color').forEach(b => b.addEventListener('click', () => {
        penPad.color = b.dataset.color;
        if (penPad.tool === 'er') penPad.tool = 'pen';
        paintPadTools();
      }));
      $$('#dpSizes .dp-size').forEach(b => b.addEventListener('click', () => {
        penPad.size = Number(b.dataset.size) || 1;
        paintPadTools();
      }));
      const penOnlyBtn = $('#dpPenOnly');
      if (penOnlyBtn) penOnlyBtn.addEventListener('click', () => {
        penPad.pencilOnly = !penPad.pencilOnly;
        paintPadTools();
        const hint = $('#dpHint');
        if (hint) hint.textContent = penPad.pencilOnly
          ? '애플 펜슬로 그립니다 · 손가락은 긋지 않습니다(아래에서 바꿀 수 있어요)'
          : '손가락·마우스로도 그립니다 · [되돌리기]는 이번에 그린 것부터 하나씩';
      });
      const dpUndo = $('#dpUndo');
      if (dpUndo) dpUndo.addEventListener('click', undoPadStep);
      const dpClear = $('#dpClear');
      if (dpClear) dpClear.addEventListener('click', clearPad);
      const dpSave = $('#dpSave');
      if (dpSave) dpSave.addEventListener('click', () => { saveDrawPad().catch(e => toast('손글씨를 저장하지 못했습니다: ' + e.message, 4000)); });
      const dpClose = $('#dpClose');
      if (dpClose) dpClose.addEventListener('click', () => {
        if (!penPad.changed) { closeDrawPad(); return; }
        confirmDialog('저장하지 않고 닫기', '그린 내용을 저장하지 않고 닫습니다. [저장]을 누르면 그날 칸에 남습니다.')
          .then(ok => { if (ok) closeDrawPad(); });
      });
      if (dpCv) {
        dpCv.addEventListener('pointerdown', padDown);
        dpCv.addEventListener('pointermove', padMove);
        dpCv.addEventListener('pointerup', padUp);
        dpCv.addEventListener('pointercancel', padUp);
        dpCv.addEventListener('lostpointercapture', padUp);
        dpCv.addEventListener('contextmenu', e => e.preventDefault());
      }
      window.addEventListener('resize', () => { if (penPad.on) layoutDrawPad(); });
      // 일간 화면 손글씨 카드 — 누르면 그 날 칸의 손글씨 판
      const dayDrawOpen = async () => {
        if (!state.dayData) return;
        await openDrawPad('day', state.dayData.date, null);
      };
      const dayWrap = $('#dayDrawWrap');
      if (dayWrap) dayWrap.addEventListener('click', dayDrawOpen);
      const dayBtn = $('#dayDrawBtn');
      if (dayBtn) dayBtn.addEventListener('click', e => { e.stopPropagation(); dayDrawOpen(); });
    }
    $('#wpbSmall').addEventListener('click', () => scaleSelectedPhoto('small'));
    $('#wpbNormal').addEventListener('click', () => scaleSelectedPhoto('normal'));
    $('#wpbLarge').addEventListener('click', () => scaleSelectedPhoto('large'));
    $('#wpbMinus').addEventListener('click', () => scaleSelectedPhoto('minus'));
    $('#wpbPlus').addEventListener('click', () => scaleSelectedPhoto('plus'));
    $('#wpbReset').addEventListener('click', () => resetSelectedPhoto());
    $('#wpbDelete').addEventListener('click', () => deleteSelectedPhoto());
    $('#wpbFront').addEventListener('click', bringSelectedPhotoFront);
    $('#wpbDone').addEventListener('click', () => setPhotoMode(false));
    // 사진 자르기 — 종이 다이어리·월별 메모·전체화면 어디서든
    $('#wpbCrop').addEventListener('click', async () => {
      const cur = selectedPhoto();
      if (!cur) { toast('먼저 사진을 눌러 선택하세요', 2400); return; }
      await openCropModal(cur.pid);
    });
    $('#mmCrop').addEventListener('click', async () => {
      const it = selectedMemoItem();
      if (!it || it.type !== 'photo') { toast('사진을 눌러 선택하세요', 2400); return; }
      await openCropModal(it.photoId);
    });
    $('#lbCrop').addEventListener('click', async e => {
      if (e) { e.preventDefault(); e.stopPropagation(); }
      const p = state.lightbox.list[state.lightbox.idx];
      if (p) await openCropModal(p.id);
    });
    // 크게 보기 확대 단추 — ＋ － 1:1 맞춤 (v1.3.3). 두 손가락·더블탭·휠도 같이 받는다
    {
      const zbtn = (id, fn) => {
        const b = $(id);
        if (b) b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); fn(); });
      };
      zbtn('#lbZoomIn', () => lbZoomTo(lb.s * 1.5));
      zbtn('#lbZoomOut', () => lbZoomTo(lb.s / 1.5));
      zbtn('#lbZoomOne', () => lbZoomTo(lb.one));
      zbtn('#lbZoomFit', () => { lb.s = 1; lb.x = 0; lb.y = 0; lbApply(); });
      bindLightboxZoom();
    }
    // 창 크기·회전이 바뀌면 크게 보기의 기준 크기를 다시 잡는다
    window.addEventListener('resize', () => {
      const el = $('#lightbox');
      if (el && !el.classList.contains('hidden')) { lbMeasure(); lbReset(); }
    });
    // 계좌 한 줄 3칸 — 폭이 바뀌면 글자 크기를 다시 맞춘다 (v1.3.10)
    const stripEl = $('#accStrip');
    if (stripEl && window.ResizeObserver) {
      let lastW = 0;
      new ResizeObserver(() => {
        const w = stripEl.clientWidth;
        if (!w || w === lastW) return;
        lastW = w;
        fitAccStrip();
      }).observe(stripEl);
    }
    $$('#cropRatios .mini-btn[data-ratio]').forEach(b => b.addEventListener('click', () => cropSetRatio(b.dataset.ratio)));
    $('#cropReset').addEventListener('click', () => cropResetBox());
    $('#cropApply').addEventListener('click', () => { applyCrop(); });
    bindCropDrag();
    // 날짜 칸 사진 — 배치 모드에서만 끌기·크기 조절을 받는다 (다시 그려도 살아 있게 위임)
    const wdPageEl = $('#wdPage');
    if (wdPageEl) {
      wdPageEl.addEventListener('pointerdown', ev => {
        if (!state.photoMode) return;
        // ○월 메모 장 사진 (v1.2.1) — 같은 규칙: 먼저 선택, 선택된 사진만 이동·크기 조절
        const memoPh = ev.target.closest ? ev.target.closest('#wmsStage .wms-item.wms-photo') : null;
        if (memoPh) { diaryMemoPointerDown(ev, memoPh); return; }
        const ph = ev.target.closest ? ev.target.closest('.wd-ph') : null;
        if (!ph) return;
        const onHandle = !!(ev.target.closest && ev.target.closest('.wd-ph-handle'));
        photoDragStart(ev, ph, onHandle ? 'resize' : 'move');
      });
      // v1.3.3 — 사진 배치가 꺼져 있을 때 사진을 톡/클릭하면 크게 보기(라이트박스)가 열린다.
      // 날짜 칸(일간으로 이동)보다 먼저 받아야 하므로 capture 단계에서 가로챈다.
      wdPageEl.addEventListener('click', ev => {
        if (state.photoMode) return;
        const t = ev.target;
        if (!t || !t.closest) return;
        // v1.5.4 — 주간 MEMO 칸 사진은 🔍 로만 크게 본다. 사진이 글자를 가로채지 않게
        //   사진 자체는 pointer-events:none 이고, 이 작은 단추만 눌린다.
        const wmZoom = t.closest('#wdPage .wd-wm-zoom');
        if (wmZoom) {
          ev.preventDefault(); ev.stopPropagation();
          const list = weekMemoPhotos(wmZoom.dataset.date);
          const idx = Math.max(0, list.findIndex(x => x.id === wmZoom.dataset.pid));
          if (list.length) openLightbox(list, idx, 'week', { date: weekMemoDateOf(wmZoom.dataset.date) });
          return;
        }
        const memoPh = t.closest('#wmsStage .wms-item.wms-photo');
        if (memoPh) {
          ev.preventDefault(); ev.stopPropagation();
          const rec = diaryMemoRec();
          if (!rec) return;
          const item = diaryMemoItem(memoPh.dataset.id);
          if (item) openDiaryMemoLightbox(rec, item);
          return;
        }
        const ph = t.closest('.wd-ph');
        if (!ph) return;
        ev.preventDefault(); ev.stopPropagation();
        if (isWeekMemoDate(ph.dataset.date)) {
          const list = weekMemoPhotos(ph.dataset.date);
          if (!list.length) return;
          openLightbox(list, Math.max(0, list.findIndex(x => x.id === ph.dataset.pid)), 'week',
            { date: weekMemoDateOf(ph.dataset.date) });
          return;
        }
        const day = state.weekDays ? state.weekDays[ph.dataset.date] : null;
        const list = (day && day.photos) || [];
        if (!list.length) return;
        openLightbox(list, Math.max(0, list.findIndex(x => x.id === ph.dataset.pid)), 'day',
          { date: ph.dataset.date });
      }, true);
    }
    bindWeekPinch();
    paintWeekMode();
    $$('#accModeSeg .seg-btn').forEach(b => b.addEventListener('click', () => {
      settings.accountMode = b.dataset.mode;
      saveSettings();
      paintAccMode();
      if (state.view === 'day' && state.dayData) renderAccount(state.dayData);
    }));
    // v1.7.8 — 🖼️ 사진 저장 화질·용량 (용량 최적화 ↔ 원본 화질 그대로)
    $$('#photoSaveSeg .seg-btn').forEach(b => b.addEventListener('click', () => {
      const m = normalizePhotoSaveMode(b.dataset.photoMode);
      if (m === photoSaveMode() && settings.photoSaveMode === m) return;
      setPhotoSaveMode(m);
      toast(m === 'original' ? '사진 저장: 원본 화질 그대로 (새 사진부터)' : '사진 저장: 용량 최적화 (새 사진부터)', 2400);
    }));
    // v1.2.3 — 상단 캘린더·백업 버튼은 없어졌다. 캘린더 동기화는 설정 안의 버튼(#calSync)에서 실행한다.
    $('#googleConnect').addEventListener('click', googleConnectNative);
    $('#googleDisconnect').addEventListener('click', googleDisconnectAll);
    $('#googleAddRead').addEventListener('click', async () => {
      if (!settings.googleNative) { toast('먼저 구글 계정을 연결해 주세요', 3200); return; }
      busy(true, '드라이브 읽기 권한을 확인하는 중…');
      try {
        const res = await bridgeCall(id => Bridge.googleSignIn(id, SCOPE_DRIVE_READ));
        if (res && res.ok) {
          settings.googleScopes = res.scopes || settings.googleScopes;
          settings.googleExpiresAt = res.expiresAt || settings.googleExpiresAt;
          saveSettings();
          paintGoogle();
          toast('드라이브 읽기 권한을 추가했습니다', 3200);
        } else {
          toast('권한을 추가하지 못했습니다: ' + ((res && res.error) || ''), 5200);
        }
      } catch (e) {
        toast('권한 요청 실패: ' + e.message, 4500);
      } finally { busy(false); }
    });
    $$('.tab').forEach(b => b.addEventListener('click', () => {
      const v = b.dataset.view;
      if (v === 'day') openDay(state.day || todayStr());
      else {
        // v1.4.1 — 주간 탭을 누르면 ○월 메모 장에 있던 것도 주간 장으로 돌아온다
        //   (예전엔 메모 장이 그대로 다시 그려져 주간 탭을 눌러도 메모 장에 머물렀다)
        if (v === 'week') state.diaryPage = 'week';
        setView(v);
      }
    }));

    /* -------- 월별 메모 툴바 -------- */
    // v1.2.3 — 월별 메모 사진은 원본 화질로 받는다(네이티브 미리 축소 없음)
    $('#memoAddPhoto').addEventListener('click', () => { setPhotoPickMode('memo'); $('#memoPhotoInput').click(); });
    $('#memoPhotoInput').addEventListener('change', async e => {
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      setPhotoPickMode('daily');            // 다음 사진 선택은 다시 일반(1080px)으로
      await addMemoPhotos(files);
    });
    $('#memoAddNote').addEventListener('click', addMemoNote);
    $('#memoZoom').addEventListener('click', toggleMemoZoom);
    // v1.2.2 — 월별 메모 ‘사진 배치’ 토글 · 완료
    $('#memoPhotoMode').addEventListener('click', () => setMemoPhotoMode(!state.memo.photoMode));
    $('#mmDone').addEventListener('click', () => setMemoPhotoMode(false));
    $('#mmSizeDown').addEventListener('click', () => scaleSelectedMemoItem(1 / 1.12));
    $('#mmSizeUp').addEventListener('click', () => scaleSelectedMemoItem(1.12));
    const mmEditBtn = $('#mmEdit');
    if (mmEditBtn) mmEditBtn.addEventListener('click', () => {
      const it = selectedMemoItem();
      if (!it || it.type !== 'note') { toast('글상자를 눌러 선택하세요', 2400); return; }
      focusNoteText(it);
    });
    $('#mmFront').addEventListener('click', bringSelectedMemoFront);
    $('#mmDelete').addEventListener('click', deleteSelectedMemoItem);
    $('#memoLineInput').addEventListener('input', () => {
      const rec = state.memo.rec;
      if (!rec) return;
      rec.note = $('#memoLineInput').value;
      scheduleMemoSave();
    });
    const memoCanvasEl = $('#memoCanvas');
    if (memoCanvasEl) memoCanvasEl.addEventListener('pointerdown', e => {
      if (!state.memo.photoMode) return;      // 종이 보기에서는 선택 해제도 받지 않는다 (v1.2.2)
      if (e.target === memoCanvasEl || (e.target.classList && e.target.classList.contains('memo-empty'))) selectMemoItem(null);
    });
    // v1.3.3 — 사진 배치가 꺼져 있을 때 사진을 톡/클릭하면 크게 보기
    if (memoCanvasEl) memoCanvasEl.addEventListener('click', e => {
      if (state.memo.photoMode) return;
      const t = e.target;
      if (!t || !t.closest) return;
      const el = t.closest('.mm-item.mm-photo');
      if (!el) return;
      e.preventDefault(); e.stopPropagation();
      const rec = state.memo.rec;
      const item = rec && rec.items.find(i => i.id === el.dataset.id);
      if (item && item.type === 'photo') openMemoLightbox(item);
    }, true);

    const weatherBtn = $('#weatherFetch');
    if (weatherBtn) weatherBtn.addEventListener('click', async () => {
      const day = dayForEdit();
      if (!day) { toast('먼저 날짜를 열어 주세요'); return; }
      await fillWeatherForDay(day);
    });
    // 📍 날씨 지역 (v1.5.7) — 카드 옆 버튼·설정 화면 버튼·고르기 창
    ['#weatherPlaceBtn', '#weatherPlaceBtn2'].forEach(sel => {
      const b = $(sel);
      if (b) b.addEventListener('click', () => openWeatherPlace());
    });
    const wpSearchBtn = $('#wpSearch');
    if (wpSearchBtn) wpSearchBtn.addEventListener('click', () => searchWeatherPlace());
    const wpQuery = $('#wpQuery');
    if (wpQuery) wpQuery.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); searchWeatherPlace(); }
    });
    $$('#wpPresets .wp-chip').forEach(b => b.addEventListener('click', () => {
      const p = WEATHER_PRESETS.find(x => x.name === b.dataset.preset);
      if (!p) return;
      setWeatherPlace(p);
      closeWeatherPlace();
    }));
    const wpHere = $('#wpHere');
    if (wpHere) wpHere.addEventListener('click', () => { useCurrentWeatherPlace(); });
    const wpClose = $('#wpClose');
    if (wpClose) wpClose.addEventListener('click', () => closeWeatherPlace());
    const wpModal = $('#weatherPlaceModal');
    if (wpModal) wpModal.addEventListener('click', e => { if (e.target.id === 'weatherPlaceModal') closeWeatherPlace(); });

    const temp = $('#tempInput');
    let tempTimer = null;
    temp.addEventListener('input', () => {
      const day = dayForEdit();
      if (!day) return;
      const value = temp.value.trim();
      cancelDayEdit(tempTimer);
      tempTimer = deferDayEdit(async () => {
        day.temp = value;
        await putDay(day);
        if (state.dayData === day) $('#tempState').textContent = '저장됨';
      }, 500);
    });

    const memo = $('#memoInput');
    let memoTimer = null;
    memo.addEventListener('input', () => {
      const day = dayForEdit();
      if (!day) return;
      const value = memo.value;
      $('#memoState').textContent = '저장 중…';
      cancelDayEdit(memoTimer);
      memoTimer = deferDayEdit(async () => {
        day.memo = value;
        await putDay(day);
        if (state.dayData === day) $('#memoState').textContent = '자동 저장 · 방금';
        memo.style.height = 'auto';
        memo.style.height = Math.max(150, memo.scrollHeight + 4) + 'px';
      }, 400);
    });

    $('#addSchedule').addEventListener('click', () => {
      const ed = $('#scheduleEditor');
      ed.classList.toggle('hidden');
      if (!ed.classList.contains('hidden')) { $('#schTime').value = ''; $('#schTitle').value = ''; $('#schTitle').focus(); }
    });
    $('#schCancel').addEventListener('click', () => $('#scheduleEditor').classList.add('hidden'));
    $('#schSave').addEventListener('click', async () => {
      const day = dayForEdit();
      if (!day) return;
      const t = $('#schTime').value;
      const title = $('#schTitle').value.trim();
      if (!title) { toast('일정 이름을 적어 주세요'); return; }
      day.schedules.push({ id: newId(), time: t, title, done: false, src: 'local' });
      await putDay(day);
      $('#scheduleEditor').classList.add('hidden');
      renderDay();
    });

    // 📔 일일일지 (v1.5.9) — 항목 추가·고치기·개별 삭제·그날 일지 비우기
    $('#addJournal').addEventListener('click', () => {
      const box = $('#journalEditor');
      const open = !box.classList.contains('hidden') && !jnState.editingId;
      if (open) { closeJournalEditor(); return; }
      openJournalEditor(null);
    });
    $('#jnNow').addEventListener('click', () => { $('#jnTime').value = nowHM(); try { $('#jnTitle').focus(); } catch (e) { /* 무시 */ } });
    $('#jnSave').addEventListener('click', saveJournalEntry);
    $('#jnTitle').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); saveJournalEntry(); } });
    $('#jnCancel').addEventListener('click', closeJournalEditor);
    $('#clearJournal').addEventListener('click', clearJournal);

    // 약 복용: 하루 1회 체크 → 누른 시각을 바로 기록, 다시 누르면 해제(시간 초기화)
    $('#medToggle').addEventListener('click', async () => {
      const day = dayForEdit();
      if (!day) return;
      const m = day.meds;
      if (m.done) { m.done = false; m.time = ''; }
      else { m.done = true; m.time = nowHM(); toast(`처방약 복용 ${m.time} 기록`); }
      await putDay(day);
      renderMeds(day);
    });
    $('#medTime').addEventListener('change', async () => {
      const day = dayForEdit();
      if (!day) return;
      const m = day.meds;
      const raw = $('#medTime').value.trim();
      if (!raw) {
        m.done = false; m.time = '';
        await putDay(day);
        renderMeds(day);
        return;
      }
      const hm = normalizeHM(raw);
      if (hm === null) {
        toast('시간은 HH:MM 형식으로 적어 주세요 (예: 08:59)');
        $('#medTime').value = m.time || '';
        return;
      }
      m.done = true; m.time = hm;
      await putDay(day);
      renderMeds(day);
    });

    const medNote = $('#medNote');
    let medTimer = null;
    medNote.addEventListener('input', () => {
      const day = dayForEdit();
      if (!day) return;
      const value = medNote.value.trim();
      cancelDayEdit(medTimer);
      medTimer = deferDayEdit(async () => {
        day.meds.note = value;
        await putDay(day);
      }, 500);
    });

    $('#addPhoto').addEventListener('click', () => { setPhotoPickMode('daily'); $('#photoInput').click(); });
    // ⚡ 전기차 충전 금액 — 숫자만 남기고 콤마 자동 포맷 · 넣는 즉시 그 달 누적을 다시 센다
    const evInput = $('#evCharge');
    let evTimer = null;
    evInput.addEventListener('input', () => {
      const formatted = fmtThousands(onlyDigits(evInput.value).slice(0, 12));
      if (formatted !== evInput.value) evInput.value = formatted;
      const day = dayForEdit();
      if (!day) return;
      day.evCharge = onlyDigits(evInput.value);
      cancelDayEdit(evTimer);
      paintEvMonth(day).catch(() => { /* 다음 입력에서 다시 센다 */ });
      evTimer = deferDayEdit(async () => {
        await putDay(day);
        if (state.dayData === day) await paintEvMonth(day);
      }, 450);
    });
    $('#evClear').addEventListener('click', async () => {
      const day = dayForEdit();
      if (!day) return;
      day.evCharge = '';
      evInput.value = '';
      await putDay(day);
      await paintEvMonth(day);
      toast('이 날 충전 금액을 지웠습니다', 2000);
    });
    $('#photoInput').addEventListener('change', async e => {
      const day = dayForEdit();
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      if (!files.length || !day) return;
      busy(true, `사진 ${files.length}장 저장 중…`);
      try {
        let added = 0;
        for (const f of files) {
          if (!/^image\//.test(f.type)) continue;
          const meta = await importPhotoFile(f, day.date, 'day');
          day.photos.push(meta);
          added++;
        }
        await putDay(day);
        revokeAll();
        if (state.dayData === day) await renderPhotoGrid(day);
        toast(`사진 ${added}장을 추가했습니다`);
      } catch (err) { toast('사진 저장 실패: ' + err.message, 4000); }
      finally { busy(false); }
    });

    // 계좌 현황 — 총 자산 칸은 직접 고쳐 쓸 수 있고, 고친 뒤에는 그 값을 유지한다
    {
      let t = null;
      $('#accAmount').addEventListener('input', e => {
        const day = dayForEdit();
        if (!day) return;
        const value = e.target.value.trim();
        cancelDayEdit(t);
        t = deferDayEdit(async () => {
          day.account.amount = value;
          const typed = amountNum(value);
          if (typed === null) { day.account.amountManual = false; day.account.amountAuto = false; }
          else {
            // 퇴직연금 + ISA 합계와 같은 값이면 자동 합산 그대로, 다르면 직접 입력으로 본다
            const sum = bothFilled(day) ? amountNum(day.account.pension) + amountNum(day.account.isa) : null;
            day.account.amountManual = !(sum !== null && sum === typed);
            day.account.amountAuto = !day.account.amountManual && sum !== null;
          }
          await putDay(day);
          if (state.dayData === day) {
            paintAccAuto(day);
            await renderAccDelta(day);
          }
        }, 500);
      });
    }
    {
      let t = null;
      $('#accNote').addEventListener('input', e => {
        const day = dayForEdit();
        if (!day) return;
        const value = e.target.value.trim();
        cancelDayEdit(t);
        t = deferDayEdit(async () => {
          day.account.note = value;
          await putDay(day);
        }, 500);
      });
    }
    // 합산 버튼 — 퇴직연금 + ISA 로 총 자산을 바로 맞춘다
    $('#accSumBtn').addEventListener('click', async () => {
      const day = dayForEdit();
      if (!day) return;
      if (!bothFilled(day)) { toast('퇴직연금과 ISA 두 칸을 모두 적어 주세요', 3200); return; }
      await applyAutoSum(day, { force: true });
      await refreshAccountFields(day);
      toast('총 자산을 ' + wonText(accountTotal(day)) + ' 로 합산했습니다', 3000);
    });
    // 퇴직연금 · ISA: 숫자만 남기고 콤마 자동 포맷 + 저장 후 전날 대비 재계산 + 두 칸이 채워지면 자동 합산
    const bindMoney = (sel, key) => {
      const el = $(sel);
      let t = null;
      el.addEventListener('input', () => {
        const formatted = fmtThousands(onlyDigits(el.value).slice(0, 15));
        if (formatted !== el.value) el.value = formatted;
        const day = dayForEdit();
        if (!day) return;
        const value = el.value;
        cancelDayEdit(t);
        t = deferDayEdit(async () => {
          day.account[key] = value;
          await applyAutoSum(day, { force: true });     // 두 칸이 채워지면 총 자산에 자동 합산
          await putDay(day);
          if (state.dayData === day) await refreshAccountFields(day);
        }, 450);
      });
    };
    bindMoney('#accPension', 'pension');
    bindMoney('#accIsa', 'isa');
    $('#idxFetch').addEventListener('click', fetchIndexes);
    $('#idxManual').addEventListener('click', () => {
      const ed = $('#idxEdit');
      if (ed.classList.contains('hidden')) openIndexEditor();
      else ed.classList.add('hidden');
    });
    $('#idxSave').addEventListener('click', saveManualIndex);
    $('#accPatchPull').addEventListener('click', pullAccountPatch);
    $('#addAccPhoto').addEventListener('click', () => { setPhotoPickMode('daily'); $('#accPhotoInput').click(); });
    // 퇴직연금 · ISA 칸의 📷 — 그 칸 전용으로 캡처를 올리고 읽은 금액을 그 칸에 바로 넣는다
    const pickAimFile = aim => {
      const inp = $('#accAimInput');
      inp.dataset.aim = aim;
      inp.value = '';
      setPhotoPickMode('daily');
      inp.click();
    };
    $('#accShotPension').addEventListener('click', e => { e.preventDefault(); pickAimFile('pension'); });
    $('#accShotIsa').addEventListener('click', e => { e.preventDefault(); pickAimFile('isa'); });
    $('#accAimInput').addEventListener('change', async e => {
      const aim = e.target.dataset.aim;
      const file = (e.target.files || [])[0];
      e.target.value = '';
      const day = dayForEdit();
      if (!file || !day || !aim) return;
      busy(true, `${AIM_LABEL[aim]} 캡처를 읽는 중…`);
      try {
        // v1.7.8 — OCR 은 저장본(긴 변 1200px)이 아니라 고른 원본 파일에서 먼저 읽는다
        const res = await ocrOriginalFile(file);
        const meta = await importPhotoFile(file, day.date, 'account');
        meta.aim = aim;
        day.account.photos.push(meta);
        await putDay(day);
        revokeAll();
        if (state.dayData === day) await renderAccPhotos(day);
        if (!ocrAvailable()) { toast('금액 자동 인식은 앱(APK)에서 동작합니다 · 직접 입력해 주세요', 3600); return; }
        if (!res || !res.ok) throw new Error((res && res.error) || '금액을 읽지 못했습니다');
        const r = await applyOcrResult(day, res, { aim });
        if (r.filled && r.filled.length) toast(`${AIM_LABEL[aim]} 칸에 ${r.filled[0]} 을 넣었습니다`, 4200);
        else toast('캡처에서 금액을 찾지 못했습니다 · 직접 입력해 주세요', 3600);
      } catch (err) {
        toast('캡처 읽기 실패: ' + err.message, 4200);
      } finally { busy(false); }
    });

    $('#accPhotoInput').addEventListener('change', async e => {
      const day = dayForEdit();
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      if (!files.length || !day) return;
      busy(true, `계좌 캡처 ${files.length}장 저장 중…`);
      const metas = [];
      const preOcr = {};
      try {
        for (const f of files) {
          if (!/^image\//.test(f.type)) continue;
          // v1.7.8 — 글자는 원본 파일에서 먼저 읽고, 저장본은 가볍게(긴 변 1200px · 82%) 담는다
          const res = await ocrOriginalFile(f);
          const meta = await importPhotoFile(f, day.date, 'account');
          day.account.photos.push(meta);
          metas.push(meta);
          if (res) preOcr[meta.id] = res;
        }
        await putDay(day);
        revokeAll();
        if (state.dayData === day) await renderAccPhotos(day);
        toast(`계좌 캡처 ${metas.length}장을 추가했습니다`);
      } catch (err) { toast('저장 실패: ' + err.message, 4000); }
      finally { busy(false); }
      // 사진을 올린 뒤 원본에서 읽어 둔 글자로 금액을 채운다(빈 칸만)
      if (metas.length) await readAmountsFromCaptures(metas, day, preOcr);
    });

    $('#accOcrRun').addEventListener('click', async () => {
      const day = dayForEdit();
      if (!day) return;
      if (!ocrAvailable()) { toast('금액 자동 인식은 앱(APK)에서 동작합니다', 3200); return; }
      const list = (day.account.photos || []);
      if (!list.length) { toast('계좌 캡처를 먼저 첨부해 주세요', 3000); return; }
      const ok = await readAmountsFromCaptures(list.slice(-2), day);
      if (!ok) toast('새로 채울 금액을 찾지 못했습니다 · 이미 적은 칸은 그대로 둡니다', 3800);
    });

    $('#lbPrev').addEventListener('click', async () => {
      state.lightbox.idx = (state.lightbox.idx - 1 + state.lightbox.list.length) % state.lightbox.list.length;
      await paintLightbox();
    });
    $('#lbNext').addEventListener('click', async () => {
      state.lightbox.idx = (state.lightbox.idx + 1) % state.lightbox.list.length;
      await paintLightbox();
    });
    // 📅 다른 날짜로 — 사진을 옮기거나 복사한다 (v1.4.0)
    $('#lbMove').addEventListener('click', e => {
      if (e) { e.preventDefault(); e.stopPropagation(); }
      const p = state.lightbox.list[state.lightbox.idx];
      const cat = state.lightbox.cat || 'day';
      if (!p || (cat !== 'day' && cat !== 'account')) return;
      const from = (state.dayData && state.dayData.date) || state.day || todayStr();
      closeLightbox();
      openMovePhotoModal(p.id, from, cat);
    });
    // 🗑 휴지통 — 한 번 누르면 바로 지우고 전체화면을 닫은 뒤 그 화면을 즉시 다시 그린다
    $('#lbDelete').addEventListener('click', async e => {
      if (e) { e.preventDefault(); e.stopPropagation(); }
      const p = state.lightbox.list[state.lightbox.idx];
      if (!p) return;
      const cat = state.lightbox.cat || 'day';
      closeLightbox();                         // 먼저 닫고 — 빠져나온 뒤에 지워지는 일이 없도록
      if (cat === 'memo') {
        const rec = state.memo.rec;
        const item = rec && rec.items.find(i => i.photoId === p.id);
        if (item) await deleteMemoPhoto(item);
        return;
      }
      if (cat === 'diaryMemo') {
        const rec = diaryMemoRec();
        const item = rec && (rec.items || []).find(i => i.photoId === p.id);
        if (item) await deleteDiaryMemoPhoto(item);
        return;
      }
      if (cat === 'account') { await deleteAccPhoto(p.id); return; }
      if (cat === 'week') {
        const ctx = state.lightbox.ctx || {};
        await deleteWeekMemoPhoto(ctx.date || ymd(weekFirstDay(state.weekStart)), p.id);
        return;
      }
      const ctx2 = state.lightbox.ctx || {};
      // 주간 칸에서 연 사진은 그 날짜 기록에서 지운다 — 일간 기록(state.dayData)이
      // 다른 날이면 엉뚱한 날을 건드리거나 못 지웠다 (v1.7.7)
      if (ctx2.date && (!state.dayData || state.dayData.date !== ctx2.date)) {
        await deleteWeekDayPhoto(ctx2.date, p.id);
        return;
      }
      await deleteDayPhoto(p.id);
    });

    $('#movePhotoCancel').addEventListener('click', () => closeMovePhotoModal());
    $('#movePhotoMove').addEventListener('click', () => transferPhotoToDate('move'));
    $('#movePhotoCopy').addEventListener('click', () => transferPhotoToDate('copy'));
    $$('[data-close="movePhotoModal"]').forEach(b => b.addEventListener('click', () => closeMovePhotoModal()));

    $('#dayDelete').addEventListener('click', async () => {
      const ok = await confirmDialog('이 날 기록 지우기', '메모·일정·사진을 포함해 이 날의 기록을 모두 지웁니다.');
      if (!ok) return;
      await deleteDay(state.dayData.date);
      toast('기록을 지웠습니다');
      await setView(state.prevView === 'day' ? 'week' : state.prevView, { silent: true });
    });

    $$('[data-close]').forEach(b => b.addEventListener('click', () => {
      $('#' + b.dataset.close).classList.add('hidden');
    }));
    $('#settingsModal').addEventListener('click', e => { if (e.target.id === 'settingsModal') closeSettings(); });
    $('#lightbox').addEventListener('click', e => {
      const t = e.target;
      if (!t || !t.id) return;
      if (t.id !== 'lightbox' && t.id !== 'lbStage' && t.id !== 'lbView') return;
      if (lbHitImage(e)) return;              // 사진을 톡한 것 — 닫지 않는다
      if (lbMovedRecently()) return;          // 확대해 끌던 손가락이 만든 click — 창을 닫지 않는다
      closeLightbox();
    });

    $('#calClientId').addEventListener('input', e => { settings.calClientId = e.target.value.trim(); saveSettings(); });
    $('#clientSecret').addEventListener('input', e => { settings.clientSecret = e.target.value.trim(); saveSettings(); });    $('#driveClientId').addEventListener('input', e => { settings.driveClientId = e.target.value.trim(); saveSettings(); });
    $('#calConnect').addEventListener('click', () => googleConnect(settings.calClientId, SCOPE_CAL, '구글 캘린더'));
    $('#calSync').addEventListener('click', () => syncCalendar(1));
    $('#calSyncMonth').addEventListener('click', () => syncCalendar(4));
    $('#driveConnect').addEventListener('click', () => googleConnect(settings.driveClientId, SCOPE_DRIVE, '구글 드라이브'));
    $('#driveBackup').addEventListener('click', driveBackup);
    $('#driveRestore').addEventListener('click', driveRestore);
    $('#exportJson').addEventListener('click', exportJson);
    $('#importJson').addEventListener('click', importJsonFile);
    $('#icsImport').addEventListener('click', () => $('#icsInput').click());
    $('#icsInput').addEventListener('change', async e => {
      const f = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!f) return;
      const text = await f.text();
      await importICS(text);
    });
    /* v1.7.1 — 구글 캘린더 비공개 주소(.ics URL) 자동 불러오기 */
    const icsUrlEl = $('#icsUrl');
    if (icsUrlEl) {
      icsUrlEl.addEventListener('input', e => { settings.icsUrl = e.target.value.trim(); saveSettings(); paintICS(); });
      icsUrlEl.addEventListener('change', () => { settings.icsUrl = icsUrlEl.value.trim(); saveSettings(); paintICS(); });
    }
    const icsShowBtn = $('#icsUrlShow');
    if (icsShowBtn) icsShowBtn.addEventListener('click', () => {
      const el = $('#icsUrl');
      if (!el) return;
      const show = el.type === 'password';
      el.type = show ? 'text' : 'password';
      icsShowBtn.textContent = show ? '🙈 숨기기' : '👁 보기';
    });
    const icsCopyBtn = $('#icsUrlCopy');
    if (icsCopyBtn) icsCopyBtn.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(ICAL_SETTINGS_URL); toast('캘린더 설정 주소를 복사했습니다', 3200); }
      catch (e) { toast('주소 · ' + ICAL_SETTINGS_URL, 7000); }
    });
    const icsSaveBtn = $('#icsSaveFetch');
    if (icsSaveBtn) icsSaveBtn.addEventListener('click', async () => {
      const v = ($('#icsUrl') ? $('#icsUrl').value : '').trim();
      if (!v) { toast('구글 캘린더 비공개 주소(.ics)를 먼저 넣어 주세요', 3200); if ($('#icsUrl')) $('#icsUrl').focus(); return; }
      settings.icsUrl = v; saveSettings();
      await syncICSFromUrl({ url: v });
    });
    const icsNowBtn = $('#icsFetchNow');
    if (icsNowBtn) icsNowBtn.addEventListener('click', async () => {
      const v = (settings.icsUrl || '').trim();
      if (!v) { toast('먼저 구글 캘린더 비공개 주소를 넣고 [저장 및 불러오기]를 눌러 주세요', 3600); return; }
      await syncICSFromUrl({ url: v });
    });
    const icsClearBtn = $('#icsClear');
    if (icsClearBtn) icsClearBtn.addEventListener('click', async () => {
      const ok = await confirmDialog('구글 캘린더 주소 지우기', '이 기기에서 구글 캘린더 주소만 지웁니다. 이미 불러온 일정은 다이어리에 그대로 남습니다.');
      if (!ok) return;
      settings.icsUrl = ''; settings.icsLastFetchAt = 0; settings.icsLastCount = 0; settings.icsLastAdded = 0; settings.icsLastError = '';
      saveSettings(); paintICS();
      toast('구글 캘린더 주소를 지웠습니다 — 불러온 일정은 그대로 남아 있습니다', 3600);
    });
    $('#wipeAll').addEventListener('click', async () => {
      const ok = await confirmDialog('모든 기록 삭제', '이 기기에 저장된 모든 날짜 기록과 사진을 지웁니다. 드라이브 백업이 있으면 나중에 복원할 수 있습니다.');
      if (!ok) return;
      const d = await db();
      await new Promise((res, rej) => {
        const t = d.transaction(['days', 'photos', 'months'], 'readwrite');
        t.objectStore('days').clear();
        t.objectStore('photos').clear();
        t.objectStore('months').clear();
        t.oncomplete = res;
        t.onerror = () => rej(t.error);
      });
      closeSettings();
      await refreshCurrentView();
      toast('모든 기록을 지웠습니다');
    });

    window.NurungjiApp = {
      // 네이티브가 고른 사진을 줄이는 동안 (v1.1.9) — 잠깐이지만 무엇을 하는지 보여 준다
      photoPrep(on, n) {
        if (on) {
          state.photoPrep = true;
          busy(true, (Number(n) > 1 ? `사진 ${n}장` : '사진') + ' 준비 중…');
        } else {
          state.photoPrep = false;
          const t = $('#busyText') ? $('#busyText').textContent || '' : '';
          if (t.indexOf('준비 중') >= 0) busy(false);   // 이미 저장 안내로 바뀌었으면 그대로 둔다
        }
      },
      handleBack() {
        // 글자를 고치는 중이면 먼저 입력을 끝낸다 (뒤로 가기로 화면이 튀지 않게)
        const ae = document.activeElement;
        if (ae && ae.isContentEditable) { ae.blur(); return true; }
        if ($('#searchModal') && !$('#searchModal').classList.contains('hidden')) { closeSearch(); return true; }
        if (!$('#lightbox').classList.contains('hidden')) { closeLightbox(); return true; }
        if (!$('#confirmModal').classList.contains('hidden')) { $('#confirmModal').classList.add('hidden'); return true; }
        if (!$('#dayOrderModal').classList.contains('hidden')) { $('#dayOrderModal').classList.add('hidden'); return true; }
        if (!$('#settingsModal').classList.contains('hidden')) { closeSettings(); return true; }
        if (state.view === 'day') { setView(state.prevView === 'day' ? 'week' : state.prevView); return true; }
        if (state.view === 'memo') { setView('week'); return true; }
        return false;
      }
    };
    window.addEventListener('keydown', e => {
      if (e.key === 'Escape') window.NurungjiApp.handleBack();
    });
  }

  /* ---------------- 네이티브 콜백 ---------------- */
  window.NurungjiNet = {
    onResult(id, status, body) {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      if (status < 0) p.reject(new Error(body || '네트워크 오류'));
      else p.resolve({ status: Number(status), body: body || '' });
    },
    onDownloaded(id, status, size) {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      if (status < 0) p.reject(new Error('다운로드 실패'));
      else p.resolve({ status: Number(status), size: Number(size) });
    }
  };
  window.NurungjiFile = {
    onSave(id, ok, detail) {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      if (ok) p.resolve({ ok: true, detail });
      else p.reject(new Error(detail || '저장 취소'));
    },
    onPick(id, ok, name, size) {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      if (ok) p.resolve({ ok: true, name, size: Number(size) });
      else p.reject(new Error('파일 선택 취소'));
    }
  };
  window.NurungjiOAuth = {
    onResult(json) {
      const data = typeof json === 'string' ? readJSON(json) : json;
      const p = pending.get(data && data.id);
      if (!p) return;
      pending.delete(data.id);
      if (data.ok) p.resolve({ ok: true, scope: data.scope, email: data.email, scopes: data.scopes, expiresAt: data.expiresAt });
      else p.reject(new Error(data.error || '연결 취소'));
    },
    onToken(id, json) {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      const data = typeof json === 'string' ? readJSON(json) : json;
      if (data && data.ok) p.resolve(data);
      else p.reject(new Error((data && data.error) || '구글 연결 확인 실패'));
    }
  };
  window.NurungjiOcr = {
    onResult(id, json) {
      const p = pending.get(id);
      if (!p) return;
      pending.delete(id);
      const data = typeof json === 'string' ? readJSON(json) : json;
      if (!data) p.reject(new Error('인식 결과를 읽지 못했습니다'));
      else if (data.ok) p.resolve(data);
      else p.reject(new Error(data.error || '금액을 읽지 못했습니다'));
    }
  };

  /* 바깥(sync.js)에서 쓰는 창구 — 항목 설정을 동기화 파일과 주고받는다 (v1.5.9) */
  window.NurungjiDiary = {
    applyPrefs: prefs => applyPrefs(prefs),
    prefs: () => prefsPayload(),
    dayFields: () => dayFieldsComplete(),
    setDayField: (k, on) => { setDayField(k, on); return dayFieldsComplete(); },
    resetDayFields: () => { resetDayFields(); return dayFieldsComplete(); },
    dayOrder: () => dayOrderList(),
    setDayOrder: list => { setDayOrder(list); return dayOrderList(); },
    resetDayOrder: () => { resetDayOrder(); return dayOrderList(); },
    moveDayField: (k, d) => { return moveDayField(k, d) ? dayOrderList() : null; },
    // 🖼️ 사진 저장 화질·용량 (v1.7.8)
    photoSaveMode: () => photoSaveMode(),
    setPhotoSaveMode: m => { setPhotoSaveMode(m); return photoSaveMode(); }
  };

  /* ---------------- 시작 ---------------- */
  // 미리보기(브라우저)에서만 열리는 점검용 창구 — 드라이브 패치 병합을 자동 점검에 쓴다.
  if (!hasBridge) window.NurungjiTest = {
    applyAccountPatch,
    // v1.7.1 — 구글 캘린더 .ics (파싱·펼치기·비공개 주소 불러오기) 점검용
    unfoldICS,
    decodeICSText,
    icsTitleText,
    parseICSEvents,
    expandICSEvents,
    parseRRule,
    icsFetchText,
    syncICSFromUrl,
    icsState: () => ({
      url: settings.icsUrl || '', lastFetchAt: Number(settings.icsLastFetchAt || 0),
      lastCount: Number(settings.icsLastCount || 0), lastAdded: Number(settings.icsLastAdded || 0),
      lastError: settings.icsLastError || '', range: icsRange()
    }),
    icsSettingsUrl: () => ICAL_SETTINGS_URL,
    // v1.6.0 — 월간 달력 점검용
    openDay,
    monthState: () => ({
      first: state.monthFirst,
      cells: $$('#monthView .mo-cell').length,
      agenda: $$('#monthView .mo-ag').length,
      month: String(monthFirstOf(state.monthFirst).getMonth() + 1),
      year: String(monthFirstOf(state.monthFirst).getFullYear()) + '년',
      foot: ($('#moFoot') || {}).textContent || '',
      title: ($('#viewTitle') || {}).textContent || '',
      visible: !!($('#monthView') && !$('#monthView').classList.contains('hidden'))
    }),
    monthGo: key => { state.monthFirst = key; return renderMonth(); },
    monthStep: n => monthStep(n),
    monthCellText: ds => { const el = $('#monthView .mo-cell[data-date="' + ds + '"]'); return el ? el.innerText : null; },
    fetchIndexes,
    applyRealtimeIndex,
    pickIndexForDate,
    parseSiseRows,
    indexDateOf,
    applyOcrResult,
    paintOcrState,
    buildYearPrint,
    clearYearPrint,
    // 미리보기 검증용: PDF 사진 화질·주간 한 장 인쇄 (v1.3.9)
    savePdf,
    buildWeekPrintHere,
    saveWeekPdfHere,
    upgradeScreenPhotosForPdf,
    restoreScreenPdfPhotos,
    pdfPhotoBlob,
    pdfPhotoMax: () => ({ screen: PDF_SCREEN_PHOTO_MAX, month: PDF_MONTH_PHOTO_MAX, year: PDF_YEAR_PHOTO_MAX }),
    weeksOfYear,
    printYearDiary,
    buildMonthPrint,
    printMonthDiary,
    awaitPrintReady,
    buildBackup,
    applyBackup,
    // 📔 일일일지 · 📋 항목 켜기/끄기 (v1.5.9)
    journalOf,
    journalLineText,
    normalizeJournal,
    openDay,
    renderJournal,
    openJournalEditor,
    closeJournalEditor,
    saveJournalEntry,
    deleteJournalEntry,
    clearJournal,
    dayCellInner,
    dayFields: () => dayFieldsComplete(),
    setDayField: (k, on) => { setDayField(k, on); return dayFieldsComplete(); },
    resetDayFields: () => { resetDayFields(); return dayFieldsComplete(); },
    // ⇅ 일간 카드 순서 (v1.7.2)
    dayOrder: () => dayOrderList(),
    setDayOrder: list => { setDayOrder(list); return dayOrderList(); },
    resetDayOrder: () => { resetDayOrder(); return dayOrderList(); },
    moveDayField: (k, d) => { return moveDayField(k, d) ? dayOrderList() : null; },
    applyPrefs: p => applyPrefs(p),
    prefs: () => prefsPayload(),
    openCropModal,
    applyCrop,
    closeCropModal,
    cropDebug: () => (cropState ? {
      pid: cropState.pid, nw: cropState.nw, nh: cropState.nh, ratio: cropState.ratio,
      box: Object.assign({}, cropState.box),
      stage: $('#cropStage') ? { w: $('#cropStage').clientWidth, h: $('#cropStage').clientHeight } : null
    } : null),
    photoMeta: async pid => { const r = await getPhoto(pid); return r ? { w: r.w, h: r.h, size: r.blob ? r.blob.size : 0, type: r.blob ? r.blob.type : '' } : null; },
    photoPickMode: () => photoPickMode,
    setPhotoPickMode,
    // 🖼️ 사진 저장 화질·용량 (v1.7.8)
    photoSaveMode: () => photoSaveMode(),
    setPhotoSaveMode: m => { setPhotoSaveMode(m); return photoSaveMode(); },
    photoSaveSpec: cat => photoSaveSpec(cat || 'day'),
    importPhotoFile: (file, dayDate, cat) => importPhotoFile(file, dayDate, cat),
    setOcrReader: fn => { ocrCallOverride = typeof fn === 'function' ? fn : null; return !!ocrCallOverride; },
    ocrAvailable: () => ocrAvailable(),
    setPhotoMode,
    setMemoPhotoMode,
    syncPhotoHeights,
    // 미리보기·점검용: 주간 종이 사진 화질·핀치 확대 초점 (v1.3.12)
    photoUrl: async (pid, kind) => await photoUrl(pid, kind),
    screenPhoto: async pid => {
      const rec = await getPhoto(pid);
      const b = await screenPhotoBlob(rec);
      return b ? { size: b.size, type: b.type || '', src: rec.blob ? 'blob' : 'thumb' } : null;
    },
    weekPhotoDebug: () => ({
      state: ($('#wdPage') || {}).dataset ? $('#wdPage').dataset.pq || '' : '',
      imgs: Array.from($$('#wdPage img[data-pid]')).map(im => ({
        pid: im.dataset.pid, q: im.dataset.q || 'thumb',
        nw: im.naturalWidth, nh: im.naturalHeight,
        w: Math.round(im.getBoundingClientRect().width * 10) / 10,
        h: Math.round(im.getBoundingClientRect().height * 10) / 10
      }))
    }),
    // 미리보기·점검용: 주간 MEMO 칸 · 사진 다른 날짜로 (v1.4.0)
    weekMemoDebug: async dateKey => {
      const d = await getDay(dateKey);
      const wm = normalizeWeekMemo((d && d.weekMemo) || { note: '', photos: [] });
      return { note: wm.note || '', photos: (wm.photos || []).map(p => ({ id: p.id, w: p.w, h: p.h, layout: p.layout || null })) };
    },
    weekMemoAdd: async (dateKey, files) => await addWeekMemoPhotos(dateKey, files),
    // 미리보기·점검용 (v1.5.4) — 그 주 일요일 기록이 조회 범위(days)에 없어도 메모를 찾아 그리는지
    weekMemoCellProbe: async sundayDate => {
      const ds = String(sundayDate || '');
      const d0 = parseYmd(ds);
      if (!d0 || isNaN(d0.getTime())) return null;
      const wk = { no: 1, year: addDays(d0, 4).getFullYear(), start: d0, end: addDays(d0, 6) };
      const html = await weekMemoCellHtml(wk, {}, 'wd', id => photoUrl(id, true));
      const host = document.createElement('div');
      host.innerHTML = html;
      const ta = host.querySelector('.wd-wm-input');
      return {
        date: ds, note: ta ? ta.value : '',
        photos: host.querySelectorAll('.wd-ph').length,
        zooms: host.querySelectorAll('.wd-wm-zoom').length,
        hasPhotoClass: !!host.querySelector('.wd-wm-body.wm-has-photo')
      };
    },
    dayPhotoLists: async date => {
      const d = await getDay(date);
      const wm = normalizeWeekMemo((d && d.weekMemo) || { note: '', photos: [] });
      return { day: (d.photos || []).map(p => p.id), account: ((d.account && d.account.photos) || []).map(p => p.id),
               week: (wm.photos || []).map(p => p.id) };
    },
    photoExists: async pid => { const r = await getPhoto(pid); return !!r; },
    photoInfo: async pid => { const r = await getPhoto(pid); return r ? { day: r.day, cat: r.cat, w: r.w, h: r.h } : null; },
    movePhoto: async (pid, from, cat, target, mode) => {
      movePhotoState = { pid: String(pid), fromDate: String(from), cat: cat || 'day' };
      const inp = $('#movePhotoDate');
      if (inp) inp.value = String(target || '');
      await transferPhotoToDate(mode === 'copy' ? 'copy' : 'move');
      return true;
    },
    weekMemoPdf: async () => {
      await buildWeekPrintHere();
      const host = $('#yearPrint');
      const cell = host ? host.querySelector('.yw-wm') : null;
      const note = cell ? (cell.querySelector('.yw-wm-note') || {}).textContent || '' : '';
      const imgs = cell ? Array.from(cell.querySelectorAll('.yw-ph')).map(el => el.dataset.pid) : [];
      return { note: note, imgs: imgs, cellW: cell ? Math.round(cell.getBoundingClientRect().width) : 0 };
    },
    weekZoomTo: (z, x, y) => {
      const focal = (typeof x === 'number' && typeof y === 'number') ? { x, y } : null;
      zoomWeekTo(z, focal);
      return { zoom: state.weekZoom, scrollLeft: $('#wdScroll') ? $('#wdScroll').scrollLeft : 0,
               scrollTop: $('#wdScroll') ? $('#wdScroll').scrollTop : 0 };
    },
    memoSelect: id => selectMemoItem(id || null),
    // 미리보기·점검용: 크게 보기(라이트박스) 상태 — 열림·배율·사진 원본 크기 (v1.3.3)
    lightboxDebug: () => ({
      open: !$('#lightbox').classList.contains('hidden'),
      cat: state.lightbox.cat || '', count: state.lightbox.list.length, idx: state.lightbox.idx,
      s: lb.s, x: lb.x, y: lb.y, one: lb.one,
      nat: { w: lb.natW, h: lb.natH }, fit: { w: lb.fitW, h: lb.fitH },
      label: $('#lbZoomVal') ? $('#lbZoomVal').textContent : '',
      transform: $('#lbImg') ? $('#lbImg').style.transform : ''
    }),
    openLightboxForTest: async (list, idx, cat) => { await openLightbox(list, idx, cat); },
    // 미리보기 점검용: 크게 보기의 배율·자리를 바로 정한다 (사진 위 글자를 보여 줄 때)
    lbSet: (s, x, y) => {
      if (typeof s === 'number') lb.s = s;
      if (typeof x === 'number') lb.x = x;
      if (typeof y === 'number') lb.y = y;
      lbApply();
      return { s: lb.s, x: lb.x, y: lb.y, one: lb.one };
    },
    goDiaryMemo: async (year, month) => { await goDiaryMemo(year, month); },
    // 미리보기 점검용: 다이어리 보기의 ○월 메모 장 상태(선택·배치)를 그대로 돌려준다
    diaryMemoDebug: () => ({
      page: state.diaryPage, month: state.diaryMemo ? state.diaryMemo.month : '',
      photoMode: state.photoMode, sel: state.photoSel,
      elCount: $$('#wmsStage .wms-item').length,
      items: diaryMemoRec() ? (diaryMemoRec().items || []).map(i => ({
        id: i.id, type: i.type, photoId: i.photoId || '', x: i.x, y: i.y, w: i.w, h: i.h, z: i.z || 1
      })) : []
    }),
    // 미리보기 점검용: 어떤 날의 전기차 충전 월 합계 (앱이 화면에 쓰는 값과 같다)
    evMonthSum: async (year, month) => await evMonthSum(year, month),
    savePhotoLayout,
    // 미리보기 점검용: 사진 자리를 바로 잡고 다시 그린다 (확대 상태 드래그 1:1 검사에 쓴다)
    setPhotoLayout: async (date, pid, layout) => {
      await savePhotoLayout(date, pid, layout);
      if (state.view === 'week' && state.weekMode === 'diary') await renderWeekDiary();
    },
    photoDebug: () => ({
      mode: state.photoMode,
      sel: state.photoSel,
      cells: $$('#wdPage .wd-ph').length,
      items: $$('#wdPage .wd-ph').map(el => {
        const b = el.getBoundingClientRect();
        return { date: el.dataset.date, pid: el.dataset.pid, free: el.classList.contains('ph-free'),
                 sel: el.classList.contains('sel'), w: Math.round(b.width), h: Math.round(b.height) };
      }),
      days: state.weekDays ? Object.keys(state.weekDays).reduce((o, k) => {
        o[k] = (state.weekDays[k].photos || []).map(p => ({ id: p.id, layout: p.layout || null }));
        return o;
      }, {}) : {}
    }),
    getDay,
    putDay,
    getMemo,
    getAllMemos,
    putMemo,
    renderMemo,
    getPhoto,
    // 미리보기 점검용: 지금 열린 달 메모의 상태와 배치를 그대로 돌려준다
    memoDebug: () => ({
      view: state.view, month: state.memoMonth, sel: state.memo.sel, photoMode: state.memo.photoMode,
      rec: state.memo.rec ? {
        month: state.memo.rec.month, note: state.memo.rec.note || '',
        items: state.memo.rec.items.map(i => ({
          id: i.id, type: i.type, photoId: i.photoId || '', x: i.x, y: i.y, w: i.w, h: i.h, z: i.z || 1, text: i.text || ''
        }))
      } : null
    }),
    // 미리보기 점검용: 특정 날짜의 실시간 응답을 그 날짜 칸에 적용해 본다
    applyIndexToDay: async (date, payload) => {
      const day = await getDay(date);
      if (state.view === 'day' && state.day === date) { state.dayData = day; await renderDay(); }
      return await applyRealtimeIndex(day, payload);
    },
    // 미리보기 점검용: 앱의 OCR 콜백과 똑같은 applyOcrResult 를 날짜에 적용한다
    applyOcrToDay: async (date, res, opts) => {
      const day = await getDay(date);
      const out = await applyOcrResult(day, res, opts);
      if (state.view === 'day' && state.day === date) {
        state.dayData = await getDay(date);
        await renderDay();
      }
      return out;
    },
    goDay: async date => { await openDay(date); },
    // 미리보기 점검용: 기분(이모티콘) 여러 개를 한 번에 저장한다 (v1.3.6)
    setMoodsToDay: async (date, keys) => {
      const d = await getDay(date);
      setMoods(d, keys || []);
      await putDay(d);
      if (state.view === 'day' && state.day === date) { state.dayData = await getDay(date); await renderDay(); }
      return { moods: d.moods, mood: d.mood };
    },
    // 미리보기·점검용: 내용 검색 (v1.3.1)
    openSearch,
    closeSearch,
    search: async q => { await runSearch(typeof q === 'string' ? q : searchState.q); return searchSnapshot(); },
    jumpFromSearch,
    searchDebug: () => searchSnapshot(),
    goWeek: async mode => {
      state.weekMode = mode === 'list' ? 'list' : 'diary';
      paintWeekMode();
      await setView('week', { silent: true });
    },
    // 미리보기 점검용: 그 날짜가 속한 주를 종이 다이어리 보기로 (날짜를 옮기지 않고 주만 맞춘다)
    goWeekOf: async dateStr => {
      if (dateStr) state.weekStart = weekStartOfDate(parseYmd(dateStr));
      state.weekMode = 'diary';
      state.diaryPage = 'week';
      paintWeekMode();
      await setView('week', { silent: true });
    },
    weekDebug: () => ({
      mode: state.weekMode, zoom: state.weekZoom, view: state.view,
      page: state.diaryPage, diaryMonth: state.diaryMonth,
      hasMemoStage: !!$('#wmsStage'), photoMode: state.photoMode,
      hasGrid: !!$('#wdPage .wd-grid'),
      cells: $$('#wdPage .wd-cell').length,
      days: $$('#wdPage .wd-day').length,
      paperW: $('#wdPage') ? Math.round($('#wdPage').getBoundingClientRect().width / (state.weekZoom || 1)) : 0,
      wide: isWideLayout(),
      moods: $$('#wdPage .wd-mood').length
    }),
    debugState: () => ({ day: state.day, dataDate: state.dayData && state.dayData.date, view: state.view }),
    // 미리보기 점검용: 일간 메모 칸과 종이 메모 칸의 ‘한 줄 글자 폭(em)’을 재어 견준다 (v1.3.5)
    memoFit: () => {
      const t = $('#memoInput');
      const out = { paperEm: PAPER_MEMO_EM };
      if (t) {
        const cs = getComputedStyle(t);
        const fs = parseFloat(cs.fontSize);
        const pad = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
        out.input = { font: +fs.toFixed(2), lh: +parseFloat(cs.lineHeight).toFixed(2),
                      room: t.clientWidth - pad, em: +((t.clientWidth - pad) / fs).toFixed(2),
                      wb: cs.wordBreak, ow: cs.overflowWrap, ls: cs.letterSpacing };
      }
      const paper = document.querySelector('.yw-memo') || document.querySelector('.wd-memo');
      if (paper) {
        const cs2 = getComputedStyle(paper);
        const pfs = parseFloat(cs2.fontSize);
        out.paper = { font: +pfs.toFixed(2), room: paper.clientWidth,
                      em: +(paper.clientWidth / pfs).toFixed(2), wb: cs2.wordBreak, ow: cs2.overflowWrap };
      }
      return out;
    },
    fitMemoInput,
    // 미리보기·점검용: 자동 업데이트 (v1.5.5)
    updateCheck: opts => checkForUpdate(opts || {}),
    updateStart: () => startUpdate(),
    updateInfo: () => updateState.info,
    updateBannerState: () => updateBanner ? {
      text: (updateBanner.querySelector('.au-text') || {}).textContent || '',
      btn: (updateBanner.querySelector('.au-btn') || {}).textContent || '',
      btnHidden: !!(updateBanner.querySelector('.au-btn') || {}).hidden,
      pct: (updateBanner.querySelector('.au-progress i') || {}).style ? (updateBanner.querySelector('.au-progress i') || {}).style.width : '',
      progressHidden: !!(updateBanner.querySelector('.au-progress') || {}).hidden,
      error: updateBanner.classList.contains('au-error'),
      connected: updateBanner.isConnected
    } : null,
    updateDismiss: () => { hideUpdateBanner(); updateState.dismissed = (updateState.info || {}).latest || ''; },
    updateReset: () => { hideUpdateBanner(); updateState.info = null; updateState.busy = false; updateState.done = false; updateState.started = false;
      try { localStorage.removeItem(UPDATE_DISMISS_KEY); } catch (e) { /* 무시 */ } updateState.dismissed = ''; },
    versionCompare: (a, b) => verNewer(a, b),
    platformKind: () => (hasBridge ? 'android' : IS_PC ? 'pc' : IS_WEBAPP ? 'web' : 'preview'),
    // v1.5.7 — ☁️ 날씨 지역 · ✍️ 손글씨
    weatherPlace,
    setWeatherPlace,
    searchWeatherPlace,
    useCurrentWeatherPlace,
    weatherPresets: () => WEATHER_PRESETS.slice(),
    openWeatherPlace,
    closeWeatherPlace,
    openDrawPad,
    closeDrawPad,
    saveDrawPad,
    undoPadStep,
    normalizeDraw,
    drawHasInk,
    paintDayDraw,
    paintDrawCanvases,
    setPenMode,
    openDrawPad,                     // 일간 카드·점검용 (v1.5.8 부터 주간 칸은 종이 위에 바로 긋는다)
    // 미리보기·점검용: 주간 종이 위 직접 필기 (v1.5.8)
    penInkState: () => ({
      on: !!state.penMode, tool: penInk.tool, color: penInk.color, size: penInk.size,
      pencilOnly: penInk.pencilOnly, order: penInk.order.length,
      cells: Array.from(penInk.cells.values()).map(c => ({
        dk: c.dk, kind: c.kind, date: c.date, ar: c.ar, strokes: c.strokes.length,
        modes: c.strokes.map(s => s.m).join(',')
      })),
      bar: !!($('#wdPenBar') && !$('#wdPenBar').classList.contains('hidden')),
      canvases: $$('#wdPage canvas.draw-layer').length
    }),
    penInkBox: dk => {
      const cv = inkCanvasOf(dk);
      if (!cv) return null;
      const b = cv.getBoundingClientRect();
      return { dk, x: b.x, y: b.y, w: b.width, h: b.height, px: cv.width, py: cv.height };
    },
    penInkInk: dk => {
      const cv = inkCanvasOf(dk);
      if (!cv) return -1;
      const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
      let n = 0;
      for (let i = 3; i < d.length; i += 400) if (d[i]) n++;
      return n;
    },
    padState: () => ({
      on: penPad.on, kind: penPad.kind, date: penPad.date, ar: penPad.ar, tool: penPad.tool,
      color: penPad.color, size: penPad.size, pencilOnly: penPad.pencilOnly, changed: penPad.changed,
      strokes: penPad.strokes.length, points: penPad.strokes.reduce((n, s) => n + s.p.length / 3, 0),
      canvas: penPad.canvas ? { w: penPad.canvas.width, h: penPad.canvas.height } : null
    }),
    padInk: () => {
      // 캔버스에 실제로 칠해진 픽셀이 있는지 (그림이 그려졌다는 증거)
      if (!penPad.canvas) return 0;
      const d = penPad.ctx.getImageData(0, 0, penPad.canvas.width, penPad.canvas.height).data;
      let n = 0;
      for (let i = 3; i < d.length; i += 400) if (d[i]) n++;
      return n;
    },
    drawInkOf: sel => {
      const cv = $(sel);
      if (!cv) return -1;
      const ctx = cv.getContext('2d');
      const d = ctx.getImageData(0, 0, cv.width, cv.height).data;
      let n = 0;
      for (let i = 3; i < d.length; i += 400) if (d[i]) n++;
      return n;
    }
  };

  async function init() {
    bind();
    paintWeatherPlace();
    paintPhotoSaveMode();
    await refreshGoogleState();
    await updateSyncLabels();
    await setView('week', { silent: true });
    autoCheckUpdate();
    /* v1.7.1 — 구글 캘린더 .ics 주소가 있으면 앱을 열 때 · 돌아올 때 · 30분마다 (6시간 지났으면) 조용히 다시 불러온다 */
    setTimeout(() => { maybeAutoICSFetch(); }, 3500);
    setInterval(() => { maybeAutoICSFetch(); }, 30 * 60 * 1000);
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') maybeAutoICSFetch(); });
  }
  init().catch(e => {
    console.error(e);
    document.body.insertAdjacentHTML('beforeend',
      `<div style="padding:16px;color:#B4482F">앱 초기화 오류: ${esc(e.message)}</div>`);
  });
})();
