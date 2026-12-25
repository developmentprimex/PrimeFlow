const statusChangeKey = "primeflow:meeting-occurrence-status-changed"

export function notifyMeetingStatusChanged() {
  try {
    window.localStorage.setItem(statusChangeKey, String(Date.now()) + "-" + Math.random())
  } catch {
    // Visible reports also refresh from the server when storage is unavailable.
  }
}

export function subscribeToMeetingRefresh(refresh: () => void) {
  const refreshVisible = () => {
    if (document.visibilityState === "visible") refresh()
  }
  const onStorage = (event: StorageEvent) => {
    if (event.key === statusChangeKey) refreshVisible()
  }
  window.addEventListener("storage", onStorage)
  window.addEventListener("focus", refreshVisible)
  document.addEventListener("visibilitychange", refreshVisible)
  const timer = window.setInterval(refreshVisible, 60_000)
  return () => {
    window.clearInterval(timer)
    window.removeEventListener("storage", onStorage)
    window.removeEventListener("focus", refreshVisible)
    document.removeEventListener("visibilitychange", refreshVisible)
  }
}
