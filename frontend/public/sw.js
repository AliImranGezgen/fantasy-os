const CACHE = "fantasy-public-v2";
const PUBLIC = [
  "/offline.html",
  "/icon-192.png",
  "/icon-512.png",
  "/icon-maskable.png",
];
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then(async (cache) => {
      await cache.addAll(PUBLIC);
      // Public static page. Authentication and private content load only after hydration.
      const shell = await fetch("/dashboard", {
        credentials: "omit",
        cache: "no-store",
      });
      if (!shell.ok || shell.redirected)
        throw new Error("Dashboard unavailable");
      const html = await shell.clone().text();
      const assets = new Set(
        Array.from(
          html.matchAll(/(?:src|href)="(\/_next\/static\/[^"]+)"/g),
          (m) => m[1],
        ),
      );
      await cache.addAll([...assets]);
      await cache.put("/capture-shell", shell);
    }),
  );
  self.skipWaiting();
});
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith("fantasy-public-") && key !== CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin)
    return;
  if (event.request.mode === "navigate") {
    // Never save HTML containing sessions or user data.
    event.respondWith(
      fetch(event.request).catch(() =>
        caches.match(
          url.pathname === "/dashboard" ? "/capture-shell" : "/offline.html",
        ),
      ),
    );
  } else if (
    PUBLIC.includes(url.pathname) ||
    url.pathname.startsWith("/_next/static/")
  ) {
    event.respondWith(
      caches
        .match(event.request)
        .then((cached) => cached || fetch(event.request)),
    );
  }
});
