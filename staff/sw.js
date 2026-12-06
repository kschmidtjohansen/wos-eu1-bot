/* WOS EU1 staff app – service worker.
   Opens instantly: the page, fonts and icons come from this device first, and the newest page is fetched at the same
   time; when it has changed, the open app shows "New version – Reload". The bot's data (/api/…) is never stored here:
   it always comes live from the server. Also shows staff notifications (new bugs, deadlines, …).
   Bump VERSION when the list below changes. */
const VERSION = 'wos-staff-v1';
const SHELL = ['./', 'manifest.json', 'fonts/figtree.woff2', 'fonts/unbounded.woff2', 'icons/icon-192.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => Promise.all(SHELL.map(u => c.add(u).catch(() => null)))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('wos-staff-') && k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function tellPages(msg, clientId) {
  // the page being opened isn't in the list yet while it loads: address it by id and give it a moment to exist
  for (let i = 0; clientId && i < 20; i++) {
    const c = await self.clients.get(clientId);
    if (c) { c.postMessage(msg); return; }
    await new Promise(r => setTimeout(r, 150));
  }
  for (const c of await self.clients.matchAll({ type: 'window' })) c.postMessage(msg);
}

self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== location.origin) return;
  if (!url.pathname.startsWith(new URL('./', self.registration.scope).pathname)) return;   // only the staff app itself
  if (/\/(api|public)\//.test(url.pathname) || url.search) return;                          // live data and ?demo: straight to the network
  if (/\.(woff2|png|svg)$/.test(url.pathname)) {                                              // fonts and icons: from the device
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then(c => c.put(req, copy)); }
      return res;
    })));
    return;
  }
  if (req.mode === 'navigate' || url.pathname.endsWith('/') || url.pathname.endsWith('/index.html')) {
    // the page: show the stored one at once, fetch the newest meanwhile, tell the app when it changed
    const key = new Request(new URL('./', self.registration.scope).href);
    e.respondWith(caches.open(VERSION).then(async cache => {
      const stored = await cache.match(key);
      const oldText = stored ? stored.clone().text() : Promise.resolve(null);   // read before the page takes the stored copy
      const fresh = fetch(key, { cache: 'no-cache' }).then(async res => {
        if (res.ok && (res.headers.get('content-type') || '').includes('text/html')) {
          const text = await res.clone().text();
          const old = await oldText;
          await cache.put(key, res.clone());
          if (old !== null && old !== text) await tellPages({ type: 'updated' }, e.resultingClientId || e.clientId);
        }
        return res;
      });
      if (stored) { e.waitUntil(fresh.catch(() => null)); return stored; }
      return fresh;
    }));
  }
});

// staff notifications
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { title: 'WOS EU1 staff', body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'WOS EU1 staff', {
    body: d.body || '', icon: 'icons/icon-192.png', badge: 'icons/icon-192.png', tag: d.tag || 'staff', renotify: true,
    data: { url: d.url || './#inbox' }
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || './#inbox', self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    for (const c of list) {
      if (c.url.startsWith(self.registration.scope) && 'focus' in c) { c.postMessage({ type: 'open', url }); return c.focus(); }
    }
    return self.clients.openWindow(url);
  }));
});
