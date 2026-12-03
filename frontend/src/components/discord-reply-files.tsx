"use client"

import * as React from "react"
import { Paperclip } from "lucide-react"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"

export type DiscordReplyReport =
  | { report: "M1" | "M2"; date: string; source?: "reaction" }
  | { report: "1H"; date: string; slot: string }
export type DiscordAttachmentFile = { url?: string; filename: string; image: boolean }

export function DiscordAttachmentFiles({ files }: { files: DiscordAttachmentFile[] }) {
  const [preview, setPreview] = React.useState<{ url: string; filename: string } | null>(null)
  const [previewFailed, setPreviewFailed] = React.useState(false)

  return (
    <>
      {files.map(({ url, filename, image }, index) => {
        const key = url ?? `${filename}-${index}`
        if (!url) return <p key={key} className="break-all text-xs">{filename}</p>
        if (!image) return (
          <a key={key} href={url} target="_blank" rel="noreferrer" className="block max-w-52 break-all text-blue-700 underline">
            {filename}
          </a>
        )
        return (
          <button key={key} type="button" className="block max-w-52 cursor-zoom-in break-all text-left text-blue-700 underline"
            onClick={() => { setPreviewFailed(false); setPreview({ url, filename }) }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={url} alt="" loading="lazy" referrerPolicy="no-referrer" className="mb-1 max-h-36 w-auto rounded object-contain" />
            {filename}
          </button>
        )
      })}
      <Dialog open={Boolean(preview)} onOpenChange={(open) => { if (!open) setPreview(null) }}>
        <DialogContent className="w-[96vw] sm:max-w-5xl" aria-describedby={undefined}>
          {preview ? (
            <>
              <DialogHeader>
                <DialogTitle className="break-all pr-8">{preview.filename}</DialogTitle>
              </DialogHeader>
              {previewFailed ? (
                <p role="status" className="text-sm">Fotografia nuk u ngarkua. Rifresko listën e skedarëve dhe provo përsëri.</p>
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={preview.url} alt={preview.filename} referrerPolicy="no-referrer" onError={() => setPreviewFailed(true)}
                  className="mx-auto max-h-[75vh] max-w-full rounded object-contain" />
              )}
            </>
          ) : null}
        </DialogContent>
      </Dialog>
    </>
  )
}

export function DiscordReplyFiles({ value, report, expanded = false }: {
  value: string; report: DiscordReplyReport; expanded?: boolean
}) {
  const { apiFetch } = useAuth()
  const [files, setFiles] = React.useState<DiscordAttachmentFile[] | null>(null)
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const source = /^(\d+)\s+(https:\/\/discord\.com\/channels\/\d+\/\d+\/(\d+))$/.exec(value)
  const [, count, discordUrl, messageId] = source ?? []
  const label = count === "1" ? "1 skedar" : `${count} skedarë`
  const query = new URLSearchParams({ report_date: report.date, message_id: messageId ?? "" })
  let endpoint = "/discord/ga-replies/attachments"
  if (report.report === "1H") {
    endpoint = "/admin/primeflow-1h-reports/staff-discord/attachments"
    query.set("report_slot", report.slot)
  } else {
    query.set("report", report.report)
    if (report.source) query.set("source", report.source)
  }
  const requestUrl = `${endpoint}?${query}`

  const load = React.useCallback(async (signal?: AbortSignal) => {
    setFiles(null)
    setError(null)
    setLoading(true)
    try {
      const response = await apiFetch(requestUrl, { signal })
      if (!response.ok) {
        const payload = await response.json().catch(() => null)
        setError(payload?.detail?.code === "discord_preview_not_configured"
          ? payload.detail.message : "Pamja paraprake nuk u ngarkua. Mund të provosh përsëri.")
        return
      }
      setFiles(await response.json())
    } catch {
      if (!signal?.aborted) setError("Pamja paraprake nuk u ngarkua. Mund të provosh përsëri.")
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [apiFetch, requestUrl])
  React.useEffect(() => {
    if (!expanded || !messageId) return
    const controller = new AbortController()
    queueMicrotask(() => {
      if (!controller.signal.aborted) void load(controller.signal)
    })
    return () => controller.abort()
  }, [expanded, load, messageId])
  if (!source) return value || "-"

  const fileList = (
    <div className="mt-2 space-y-2">
      {loading ? <p role="status">Duke hapur skedarët…</p> : null}
      {error ? <p role="status" className="max-w-60 whitespace-normal">{error}</p> : null}
      {error && expanded ? <button type="button" className="text-blue-700 underline" onClick={() => void load()}>Provo përsëri</button> : null}
      {files?.length === 0 ? <p role="status">Mesazhi nuk ka më bashkëngjitje.</p> : null}
      {files?.length ? <DiscordAttachmentFiles files={files} /> : null}
      <a href={discordUrl} target="_blank" rel="noreferrer" className="block whitespace-nowrap text-blue-700 underline">
        Hap në Discord
      </a>
    </div>
  )
  return (
    <>
      {expanded ? fileList : (
        <details className="min-w-28" onToggle={(event) => {
          if (event.currentTarget.open && !loading) void load()
        }}>
          <summary className="cursor-pointer whitespace-nowrap font-medium text-blue-700">
            <Paperclip className="ml-1 inline size-3" /> {label}
          </summary>
          {fileList}
        </details>
      )}
    </>
  )
}
