// Telefona kurulan uygulamanın arka plan dosyası. Hiçbir sayfa cihazda saklanmaz (borç ve kişi bilgisi);
// bağlantı yoksa aşağıdaki sayfa gösterilir. CSS, JS ve ikonları tarayıcının kendi önbelleği tutar.
var CEVRIMDISI = '<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' +
  '<title>İnternet yok — Apartio</title><style>body{margin:0;min-height:100vh;display:grid;place-content:center;justify-items:center;gap:12px;padding:24px;' +
  'box-sizing:border-box;text-align:center;font:1rem/1.5 system-ui,sans-serif;color:#f1f4fa;background:#1f3a5f}h1{margin:8px 0 0;font-size:1.5rem}p{margin:0}' +
  'button{margin-top:12px;padding:12px 24px;font:inherit;font-weight:600;color:#2a1d05;background:#ffd27a;border:0;border-radius:8px}</style>' +
  '<svg width="60" height="78" viewBox="0 0 20 26" aria-hidden="true"><rect x="1" y="1" width="18" height="25" rx="1.5" fill="#64748f"/>' +
  '<path fill="#1d2c48" d="M4 4h4v3H4zM12 4h4v3h-4zM4 9h4v3H4zM12 9h4v3h-4zM4 14h4v3H4zM12 14h4v3h-4zM7.5 20h5v6h-5z"/></svg>' +
  '<h1>İnternet yok</h1><p>Bağlantınızı kontrol edip yeniden deneyin.</p><button onclick="location.reload()">Yeniden dene</button></html>';

self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (e) { e.waitUntil(self.clients.claim()); });

self.addEventListener("fetch", function (e) {
  if (e.request.mode !== "navigate" || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).catch(function () {
    return new Response(CEVRIMDISI, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } });
  }));
});

self.addEventListener("push", function (e) {
  var veri = e.data ? e.data.json() : {};
  e.waitUntil(self.registration.showNotification("Apartio", {
    body: veri.body || "Yeni bildiriminiz var", icon: "/static/ikon-192.png", data: veri.link || "/"
  }));
});

self.addEventListener("notificationclick", function (e) {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then(function (acik) {
    return acik.length ? acik[0].focus().then(function (p) { return p.navigate(e.notification.data); }) : self.clients.openWindow(e.notification.data);
  }));
});
