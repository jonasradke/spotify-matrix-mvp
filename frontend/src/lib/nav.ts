/** Navigate: "home", "display", "settings" or "settings/<area>". The shell listens for "matrix:route". */
export function go(to: string) {
  history.pushState(null, "", to === "home" ? location.pathname : `#${to}`)
  window.dispatchEvent(new Event("matrix:route"))
  window.scrollTo({ top: 0 })
}
