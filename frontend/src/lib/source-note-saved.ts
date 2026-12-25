type Listener = (content: string) => void

// A note can have multiple task copies with unchanged report titles.
const listeners = new Map<string, Set<Listener>>()

export function onSourceNoteSaved(path: string, listener: Listener) {
  const group = listeners.get(path) ?? new Set<Listener>()
  listeners.set(path, group)
  group.add(listener)
  return () => {
    group.delete(listener)
    if (!group.size) listeners.delete(path)
  }
}

export function notifySourceNoteSaved(path: string, content: string) {
  listeners.get(path)?.forEach(listener => listener(content))
}
