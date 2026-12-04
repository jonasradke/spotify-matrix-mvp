// Service worker: makes the web UI installable and lets it open without a connection.
// Pages: network first (always the newest version), the last copy when the Matrix is unreachable.
// /assets: file names carry a content hash, so a cached copy is always right.
// API, login and live preview are never cached.
const CACHE = "matrix-v1"

self.addEventListener("install", () => self.skipWaiting())
self.addEventListener("activate", (e) =>
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  ),
)

self.addEventListener("fetch", (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (req.method !== "GET" || url.origin !== location.origin) return

  if (url.pathname.startsWith("/assets/")) {
    e.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) caches.open(CACHE).then((c) => c.put(req, res.clone()))
        return res
      })),
    )
    return
  }

  if (req.mode === "navigate" && url.pathname === "/") {
    e.respondWith(
      fetch(req).then((res) => {
        // only a real page, not the redirect to /login
        if (res.ok && !res.redirected) caches.open(CACHE).then((c) => c.put("/", res.clone()))
        return res
      }).catch(() => caches.match("/").then((hit) => hit || Response.error())),
    )
  }
})
