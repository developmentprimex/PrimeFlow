type ViewMode = "department" | "mine"

export function departmentViewNavigation<Tab extends string>(
  params: Pick<URLSearchParams, "get">,
  tabs: readonly { id: Tab }[],
) {
  const tab = params.get("tab")
  const normalizedTab = tab === "tasks" ? "no-project" : tab
  const activeTab = tabs.find(({ id }) => id === normalizedTab)?.id ?? "all"
  const viewMode: ViewMode = params.get("view") === "mine" ? "mine" : "department"

  function replaceParam(key: "tab" | "view", value: string) {
    const url = new URL(window.location.href)
    if (url.searchParams.get(key) === value) return
    url.searchParams.set(key, value)
    window.history.replaceState(null, "", url)
  }

  return {
    activeTab,
    viewMode,
    setActiveTab: (tab: Tab) => replaceParam("tab", tab),
    setViewMode: (view: ViewMode) => replaceParam("view", view),
  }
}
