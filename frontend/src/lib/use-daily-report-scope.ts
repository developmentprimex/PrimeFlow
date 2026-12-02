"use client"

import * as React from "react"

export function useDailyReportScope<T>(scope: string, initial: T) {
  const [state, setState] = React.useState<{ scope: string; value: T }>()
  const currentScope = React.useRef(scope)
  React.useLayoutEffect(() => {
    currentScope.current = scope
  }, [scope])

  const setValue = React.useCallback((update: React.SetStateAction<T>) => {
    if (currentScope.current !== scope) return
    setState((previous) => {
      if (currentScope.current !== scope) return previous
      const value = previous?.scope === scope ? previous.value : initial
      return { scope, value: typeof update === "function" ? (update as (value: T) => T)(value) : update }
    })
  }, [initial, scope])

  return [state?.scope === scope ? state.value : initial, setValue] as const
}
