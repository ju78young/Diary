'use strict';
/* ============================================================
   누룽지 위클리 다이어리 · 아이패드 웹(PWA) 껍데기 캐시 (v1.5.0)

   홈 화면에 추가한 뒤나 인터넷이 잠깐 끊겼을 때도 다이어리가 열리도록
   화면 파일만 미리 받아 둔다. 기록(IndexedDB)·구글 동기화는 건드리지 않는다.

   · 화면(index.html)은 늘 새것을 먼저 받아 보고, 안 되면 받아 둔 것을 연다
   · css·js·글꼴·아이콘은 받아 둔 것을 먼저 주고 뒤에서 새것으로 바꾼다
   · 버전(CACHE)이 바뀌면 예전 캐시는 지운다
   ============================================================ */
const CACHE = 'nurungji-diary-1.5.0-photo1';
const SHELL = [
  './',
  './index.html',
  './styles.css',
  './app.js',
  './sync.js',
  './manifest.webmanifest',
  './fonts/BMJUA_ttf.ttf',
  './icons/icon-180.png',
  './icons/icon-192.png',
  './icons/icon-512.png'
];

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    // 한 파일이 없어도 나머지는 받아 둔다
    await Promise.all(SHELL.map(u => c.add(new Request(u, { cache: 'reload' })).catch(() => {})));
    self.skipWaiting();
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;              // 구글 API 는 그대로 지나간다

  // 화면 이동 — 새것 먼저, 실패하면 받아 둔 화면
  if (req.mode === 'navigate') {
    e.respondWith((async () => {
      try {
        const fresh = await fetch(req);
        const c = await caches.open(CACHE);
        c.put('./index.html', fresh.clone()).catch(() => {});
        return fresh;
      } catch (err) {
        const c = await caches.open(CACHE);
        return (await c.match('./index.html')) || (await c.match('./')) || Response.error();
      }
    })());
    return;
  }

  // 그 밖의 같은 곳 파일 — 받아 둔 것 먼저 주고, 뒤에서 새것으로 바꾼다
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    const hit = await c.match(req, { ignoreSearch: true });
    const net = fetch(req).then(r => {
      if (r && r.status === 200) c.put(req, r.clone()).catch(() => {});
      return r;
    }).catch(() => null);
    if (hit) return hit;
    return (await net) || new Response('', { status: 504, statusText: 'offline' });
  })());
});
