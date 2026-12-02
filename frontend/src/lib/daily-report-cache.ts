import { readPersistentPageCache, writePersistentPageCache } from "@/lib/persistent-page-cache"
import type { DailyReportResponse } from "@/lib/types"

export async function loadDailyReportWithCache(
  cacheKey: string,
  request: () => Promise<DailyReportResponse | null>,
  apply: (report: DailyReportResponse | null) => void,
  isCurrent: () => boolean,
) {
  let requestFinished = false
  void readPersistentPageCache<DailyReportResponse>(cacheKey).then((cached) => {
    if (cached && !requestFinished && isCurrent()) apply(cached)
  })

  const fresh = await request().catch(() => null)
  requestFinished = true
  if (!isCurrent()) return
  apply(fresh)
  if (fresh) void writePersistentPageCache(cacheKey, fresh)
}
