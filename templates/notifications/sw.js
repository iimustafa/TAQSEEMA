{% load static %}/* KAMMELNA service worker (version {{ version }}).
   - Offline: pages always come from the network; when there is none, a small offline page is shown.
     Signed-in pages are never stored, so nothing private stays on the device.
   - Push: shows KAMMELNA notifications and opens the right page when one is tapped. */
const CACHE = "kammelna-app-{{ version }}";
const OFFLINE = "{% url 'offline' %}";
const KEEP = [OFFLINE, "{% static 'css/site.css' %}?v=22", "{% static 'img/logo-mark.svg' %}?v=3", "{% url 'wallet:icon' 192 %}"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(KEEP)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((n) => n.startsWith("kammelna-app-") && n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET" || new URL(request.url).origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
    return;
  }
  if (KEEP.some((path) => request.url.endsWith(path))) {
    event.respondWith(caches.match(request).then((hit) => hit || fetch(request)));
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = { title: "تقسيمة", body: event.data ? event.data.text() : "" }; }
  const title = data.title || "تقسيمة";
  event.waitUntil(self.registration.showNotification(title, {
    body: data.body || "",
    tag: data.tag || undefined,
    icon: "{% url 'wallet:icon' 192 %}",
    badge: "{% url 'wallet:icon' 192 %}",
    lang: "ar",
    dir: "rtl",
    timestamp: data.ts || Date.now(),
    data: { url: data.url || "/notifications/" },
    actions: [{ action: "open", title: "افتح" }],
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data && event.notification.data.url || "/notifications/", self.location.origin);
  if (target.origin !== self.location.origin) return;  // only KAMMELNA pages
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
    for (const client of windows) {
      if (new URL(client.url).origin === self.location.origin && "focus" in client) {
        return client.navigate(target.href).then((c) => (c || client).focus()).catch(() => client.focus());
      }
    }
    return self.clients.openWindow(target.href);
  }));
});
