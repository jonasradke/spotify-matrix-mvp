import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react"
import { toast } from "sonner"

import { api, ApiError, waitForRestart, type AppState } from "@/lib/api"

type Store = {
  state: AppState | null
  online: boolean
  restarting: string | null
  refresh: () => Promise<void>
  /** Shows "restarting" in the header and reloads once the panel is back. */
  restart: (label: string, maxSeconds?: number) => Promise<void>
}

const Ctx = createContext<Store | null>(null)

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AppState | null>(null)
  const [online, setOnline] = useState(true)
  const [restarting, setRestarting] = useState<string | null>(null)
  const first = useRef(true)

  const refresh = useCallback(async () => {
    try {
      const s = await api<AppState>("GET", "/api/state", undefined, true)
      setState(s)
      setOnline(true)
      if (first.current) {
        first.current = false
        if (sessionStorage.getItem("panelApplied")) {
          sessionStorage.removeItem("panelApplied")
          if (s.display_error) toast.error("Die Matrix startet mit diesen Einstellungen nicht – siehe Einstellungen → Panel")
          else toast.success(`Panel läuft mit den neuen Einstellungen (${s.size[0]} × ${s.size[1]})`)
        }
      }
    } catch (e) {
      if (e instanceof ApiError && e.message === "offline") setOnline(false)
    }
  }, [])

  const restart = useCallback(async (label: string, maxSeconds = 60) => {
    toast(label)
    setRestarting("Startet neu…")
    const back = await waitForRestart(maxSeconds)
    if (!back) {
      setRestarting(null)
      setOnline(false)
      toast.error("Die Matrix antwortet noch nicht – bitte später neu laden")
    }
  }, [])

  useEffect(() => {
    refresh()
    const t = setInterval(refresh, 3000)
    return () => clearInterval(t)
  }, [refresh])

  useEffect(() => {
    if (state) document.title = state.settings.system.name
  }, [state?.settings.system.name]) // eslint-disable-line react-hooks/exhaustive-deps

  return <Ctx.Provider value={{ state, online, restarting, refresh, restart }}>{children}</Ctx.Provider>
}

export function useStore(): Store {
  const s = useContext(Ctx)
  if (!s) throw new Error("useStore outside StoreProvider")
  return s
}
