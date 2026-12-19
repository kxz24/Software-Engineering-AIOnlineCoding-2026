// 仅缓存应用外壳，答题数据由工作台按账号管理。
const cacheName = "exam-shell-v1";
async function cacheShell() {
    const cache = await caches.open(cacheName);
    const page = await fetch("/", { cache: "reload" });
    const html = await page.clone().text();
    const assets = [...html.matchAll(/(?:src|href)="(\/static\/[^"]+\.(?:js|css))"/g)].map(m => m[1]);
    if (!page.ok || !assets.length) throw Error("应用资源不可用");
    await cache.addAll(assets);
    await cache.put("/", page);
}
self.addEventListener("install", event => event.waitUntil(cacheShell()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
    const request = event.request;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== location.origin) return;
    if (request.mode === "navigate" && /^\/exams\/\d+\/workbench$/.test(url.pathname)) {
        event.respondWith(fetch(request).catch(() => caches.open(cacheName).then(c => c.match("/"))));
        event.waitUntil(cacheShell().catch(() => undefined));
    } else if (url.pathname.startsWith("/static/")) {
        event.respondWith(fetch(request).catch(() => caches.open(cacheName).then(c => c.match(request))));
    }
});
