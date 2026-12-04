/** Registers the service worker (installable app, opens without a connection). Needs a trusted
 *  HTTPS address or localhost; with the panel's self-signed certificate browsers may refuse it,
 *  then the page simply works as before. */
export function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {})
  })
}
