export const TASK_MARKER_OPTIONS = [
  { value: "EXCLAMATION", label: "!" },
  { value: "DOUBLE_EXCLAM", label: "!!" }, { value: "CLIENT_URGENT", label: "!!!" },
  { value: "QUESTION", label: "?" },
  { value: "SHARE", label: "SHARE" }, { value: "MONITOR", label: "👁" },
  { value: "CLOSE", label: "X" }, { value: "M2", label: "M2" },
  { value: "M3", label: "M3" }, { value: "M2_M3", label: "M2/3" },
  { value: "GENT", label: "GENT" }, { value: "KA", label: "KA" },
  { value: "FLAG", label: "GA" }, { value: "F", label: "F" },
  { value: "BZ1N1", label: "BZ1N1" },
] as const

export type SingleTaskMarker = typeof TASK_MARKER_OPTIONS[number]["value"]
export type TaskMarkerValue = SingleTaskMarker | `${SingleTaskMarker},${SingleTaskMarker}`

export function isGaMarkerUser(email?: string | null): boolean {
  return email?.trim().toLowerCase() === "ga@primexeu.com"
}

export function splitTaskMarkers(value?: string | null): SingleTaskMarker[] {
  return (value || "").split(",").filter((item): item is SingleTaskMarker =>
    TASK_MARKER_OPTIONS.some(option => option.value === item))
}

export function hasDeliveryMarker(value?: string | null): boolean {
  return splitTaskMarkers(value).some(marker => marker === "M2" || marker === "M2_M3" || marker === "M3")
}

export function taskMarkerLabel(value?: string | null, byGa = false): string {
  const label = splitTaskMarkers(value).map(marker =>
    TASK_MARKER_OPTIONS.find(option => option.value === marker)!.label).join(" + ")
  return label && byGa ? `(${label})` : label
}

export function toggleTaskMarker(value: string | null | undefined, marker: SingleTaskMarker): TaskMarkerValue | null {
  const current = splitTaskMarkers(value)
  const next = current.includes(marker) ? current.filter(item => item !== marker)
    : current.length < 2 ? [...current, marker] : current
  return next.join(",") as TaskMarkerValue || null
}

// An auto-height report iframe can extend far beyond the visible viewport.
export function openTaskMarkerPicker(anchor: HTMLElement, value: string, signal: AbortSignal): Promise<string | null> {
  const frame = anchor.ownerDocument.defaultView?.frameElement
  const document = frame?.ownerDocument ?? anchor.ownerDocument
  const view = document.defaultView
  if (signal.aborted || !view) return Promise.resolve(null)

  return new Promise(resolve => {
    const dialog = document.createElement("dialog")
    dialog.style.cssText = "position:fixed;inset:auto;top:12px;left:12px;margin:0;box-sizing:border-box;border:1px solid #93c5fd;border-radius:12px;padding:16px;width:min(300px,calc(100% - 24px));max-width:none;max-height:calc(100% - 24px);overflow:auto;color:#0f2a5f;background:white;box-shadow:0 12px 40px #0004;font:14px Arial,sans-serif"
    const title = document.createElement("h3")
    title.textContent = "Simbolet (maksimumi 2)"
    title.style.cssText = "margin:0 0 10px;font-size:16px;font-weight:700"
    dialog.append(title)
    const grid = document.createElement("div")
    grid.style.cssText = "display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px"
    dialog.append(grid)
    let draft = value
    const inputs: HTMLInputElement[] = []
    const refresh = () => {
      const chosen = splitTaskMarkers(draft)
      inputs.forEach(input => { input.checked = chosen.includes(input.value as SingleTaskMarker); input.disabled = chosen.length >= 2 && !input.checked })
    }
    TASK_MARKER_OPTIONS.forEach(option => {
      const label = document.createElement("label")
      label.style.cssText = "display:inline-flex;align-items:center;gap:5px;padding:6px 3px;font-weight:900;color:#dc2626;white-space:nowrap"
      const input = document.createElement("input")
      input.type = "checkbox"; input.value = option.value
      input.addEventListener("change", () => { draft = toggleTaskMarker(draft, option.value) || ""; refresh() })
      inputs.push(input); label.append(input, document.createTextNode(option.label)); grid.append(label)
    })
    const position = () => {
      const margin = 12
      const gap = 8
      const viewport = document.documentElement
      const trigger = anchor.getBoundingClientRect()
      const frameRect = frame?.getBoundingClientRect()
      const triggerLeft = trigger.left + (frameRect?.left ?? 0) + (frame?.clientLeft ?? 0)
      const triggerTop = trigger.top + (frameRect?.top ?? 0) + (frame?.clientTop ?? 0)
      const { width, height } = dialog.getBoundingClientRect()
      const below = triggerTop + trigger.height + gap
      const above = triggerTop - height - gap
      const spaceBelow = viewport.clientHeight - margin - below
      const spaceAbove = triggerTop - gap - margin
      const preferredTop = height <= spaceBelow || spaceBelow >= spaceAbove ? below : above
      dialog.style.left = `${Math.max(margin, Math.min(triggerLeft, viewport.clientWidth - width - margin))}px`
      dialog.style.top = `${Math.max(margin, Math.min(preferredTop, viewport.clientHeight - height - margin))}px`
    }
    const finish = (result: string | null) => {
      signal.removeEventListener("abort", cancel)
      view.removeEventListener("resize", position)
      dialog.close()
      dialog.remove()
      if (!signal.aborted && anchor.isConnected) anchor.focus({ preventScroll: true })
      resolve(result)
    }
    const cancel = () => finish(null)
    const actions = document.createElement("div")
    actions.style.cssText = "display:flex;gap:8px;margin-top:12px"
    for (const [text, action] of [["Anulo", () => finish(null)], ["Ruaj", () => finish(draft)]] as const) {
      const button = document.createElement("button")
      button.type = "button"; button.textContent = text; button.addEventListener("click", action)
      button.style.cssText = "padding:6px 14px;border:1px solid #93c5fd;border-radius:6px;background:#eff6ff;color:#0f2a5f;cursor:pointer"
      actions.append(button)
    }
    dialog.addEventListener("cancel", event => { event.preventDefault(); cancel() })
    dialog.setAttribute("aria-label", "Simbolet (maksimumi 2)")
    dialog.append(actions); document.body.append(dialog); refresh(); dialog.showModal(); position()
    signal.addEventListener("abort", cancel, { once: true })
    view.addEventListener("resize", position)
  })
}
