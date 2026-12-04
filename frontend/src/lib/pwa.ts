import { useSyncExternalStore } from "react"

/* Service worker (installable app, opens without a connection) and whether this browser
 * trusts the Matrix's certificate: browsers refuse a service worker on an untrusted
 * certificate, so a failed registration means "install the certificate first". */

export type Trust = "checking" | "trusted" | "untrusted" | "unsupported"
type Pwa = { trust: Trust; canInstall: boolean; installed: boolean }

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> }

let pwa: Pwa = {
  trust: "checking",
  canInstall: false,
  installed: window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true,
}
let installEvent: InstallEvent | null = null
const listeners = new Set<() => void>()
const set = (next: Partial<Pwa>) => {
  pwa = { ...pwa, ...next }
  listeners.forEach((l) => l())
}

export function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) {
    set({ trust: "unsupported" })
    return
  }
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault()
    installEvent = e as InstallEvent
    set({ canInstall: true })
  })
  window.addEventListener("appinstalled", () => set({ installed: true, canInstall: false }))
  navigator.serviceWorker
    .register("/sw.js")
    .then(() => set({ trust: "trusted" }))
    .catch(() => set({ trust: "untrusted" }))
}

export async function promptInstall() {
  if (!installEvent) return
  await installEvent.prompt()
  installEvent = null
  set({ canInstall: false })
}

export function usePwa(): Pwa {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => pwa,
  )
}

export function platform(): "ios" | "android" | "windows" | "mac" | "other" {
  const ua = navigator.userAgent
  if (/iPhone|iPad|iPod/.test(ua) || (ua.includes("Mac") && navigator.maxTouchPoints > 1)) return "ios"
  if (/Android/.test(ua)) return "android"
  if (/Windows/.test(ua)) return "windows"
  if (/Mac/.test(ua)) return "mac"
  return "other"
}
