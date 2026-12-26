/**
 * Service Worker خفيف لتطبيق "الراصد والمُقدِّم الذكي" (PWA).
 * - يمكّن تثبيت التطبيق على سطح المكتب (Windows/Mac) والشاشة الرئيسية (Android).
 * - يخزّن الأصول الأساسية وصفحة عدم الاتصال دون اعتراض WebSocket أو APIs الخاصة بـ Streamlit.
 */

const CACHE_NAME = "freelance-radar-pwa-v1";
const PRECACHE_URLS = [
  "/manifest.json",
  "/offline.html",
  "/favicon.ico",
  "/apple-touch-icon.png",
  "/icons/icon-192.png",
  "/icons/icon-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  // لا نعترض مسارات Streamlit الحية أو WebSocket أو الطلبات الخارجية
  if (
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/_stcore") ||
    url.pathname.startsWith("/stream") ||
    url.pathname.startsWith("/media") ||
    url.pathname.startsWith("/component")
  ) {
    return;
  }

  // استراتيجية Network-First للتنقل مع الرجوع لصفحة عدم الاتصال العربية عند انقطاع السيرفر
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).catch(() => caches.match("/offline.html"))
    );
    return;
  }

  // استراتيجية Cache-First للأيقونات والملفات الثابتة الخاصة بـ PWA
  if (
    url.pathname.startsWith("/icons/") ||
    url.pathname === "/manifest.json" ||
    url.pathname === "/favicon.ico" ||
    url.pathname === "/apple-touch-icon.png"
  ) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
          }
          return resp;
        });
      })
    );
  }
});
