"use client"

import * as React from "react"
import { FileText, Paperclip } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"

export type DiscordReplyReport =
  | { report: "M1" | "M2"; date: string; source?: "reaction" }
  | { report: "1H"; date: string; slot: string }
  | { report: "delivery"; date: string }
export type DiscordAttachmentFile = { url?: string; filename: string; image: boolean }
type DiscordFile = DiscordAttachmentFile & { url: string }
export type DiscordReportFileSource = { value: string; report: DiscordReplyReport }
type DocumentPreview =
  | { kind: "pdf"; url: string }
  | { kind: "text"; text: string; truncated: boolean }
  | { kind: "table"; truncated: boolean; sheets: { name: string; rows: string[][] }[] }

export function DiscordAttachmentFiles({ files, requestUrl }: { files: DiscordAttachmentFile[]; requestUrl?: string }) {
  const [preview, setPreview] = React.useState<DiscordFile | null>(null)

  return (
    <>
      {files.map(({ url, filename, image }, index) => {
        const key = url ?? `${filename}-${index}`
        if (!url) return <p key={key} className="break-all text-xs">{filename}</p>
        const file = { url, filename, image }
        if (!mediaKind(file, requestUrl)) return (
          <a key={key} href={url} target="_blank" rel="noreferrer" className="block max-w-52 break-all text-blue-700 underline">
            {filename}
          </a>
        )
        return (
          <button key={key} type="button" className="block max-w-52 cursor-zoom-in break-all text-left text-blue-700 underline"
            onClick={() => setPreview(file)}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {image ? <img src={url} alt="" loading="lazy" referrerPolicy="no-referrer" className="mb-1 max-h-36 w-auto rounded object-contain" />
              : <FileText aria-hidden="true" className="mr-1 inline size-4" />}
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
              <DiscordFilePreview key={preview.url} file={preview} requestUrl={requestUrl} />
              <Button asChild variant="outline" size="sm" className="justify-self-end">
                <a href={preview.url} target="_blank" rel="noreferrer" download={preview.filename}>Shkarko skedarin</a>
              </Button>
            </>
          ) : null}
        </DialogContent>
      </Dialog>
    </>
  )
}

const MESSAGE_SOURCE = /^(\d+)\s+(https:\/\/discord\.com\/channels\/\d+\/\d+\/(\d+))$/
const DOCUMENT_EXTENSIONS = /\.(pdf|docx|xlsx|xlsm|xls|csv|txt)$/i

function attachmentId(url: string) {
  return /^https:\/\/(?:cdn\.discordapp\.com|media\.discordapp\.net)\/attachments\/\d+\/(\d+)\//.exec(url)?.[1]
}

function mediaKind(file: DiscordFile, requestUrl?: string) {
  if (file.image) return "image"
  if (!requestUrl) return null
  if (/\.(mp4|webm|mov)$/i.test(file.filename)) return "video"
  if (/\.(mp3|m4a|wav|ogg|opus)$/i.test(file.filename)) return "audio"
  if (DOCUMENT_EXTENSIONS.test(file.filename) && attachmentId(file.url)) return "document"
  return null
}

export function installDiscordReportPreviewLinks(
  document: Document | null,
  report: Extract<DiscordReplyReport, { report: "M1" | "M2" }>,
  onOpen: (source: DiscordReportFileSource) => void,
) {
  for (const link of document?.querySelectorAll<HTMLAnchorElement>('a[href^="https://discord.com/channels/"]') ?? []) {
    const count = /^\s*(\d+)\s+skedar/i.exec(link.textContent ?? "")?.[1]
    const cell = link.closest("td")
    const table = cell?.closest("table")
    const headers = Array.from(table?.rows[0]?.cells ?? [], (header) => header.textContent?.trim())
    const value = `${count} ${link.href}`
    if (!cell || headers[cell.cellIndex] !== "SKEDARËT" || !MESSAGE_SOURCE.test(value)) continue
    const source = headers.includes("REAGIMI") ? "reaction" : undefined
    link.textContent = count === "1" ? "Hap 1 skedar" : `Hap ${count} skedarë`
    link.onclick = (event) => {
      event.preventDefault()
      onOpen({ value, report: { ...report, source } })
    }
  }
}

export function DiscordReportFilesDialog({ selection, onClose }: { selection: DiscordReportFileSource | null; onClose: () => void }) {
  return <Dialog open={Boolean(selection)} onOpenChange={(open) => { if (!open) onClose() }}>
    <DialogContent aria-describedby={undefined}>
      <DialogHeader><DialogTitle>Skedarët nga Discord</DialogTitle></DialogHeader>
      {selection && <DiscordReplyFiles key={selection.value} value={selection.value} report={selection.report} expanded />}
    </DialogContent>
  </Dialog>
}

export function DiscordReplyFiles({ value, report, expanded = false, fallbackNames }: {
  value: string; report: DiscordReplyReport; expanded?: boolean; fallbackNames?: string[]
}) {
  const { apiFetch } = useAuth()
  const [files, setFiles] = React.useState<DiscordAttachmentFile[] | null>(null)
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const source = MESSAGE_SOURCE.exec(value)
  const [, count, discordUrl, messageId] = source ?? []
  const label = count === "1" ? "1 skedar" : `${count} skedarë`
  const query = new URLSearchParams({ report_date: report.date, message_id: messageId ?? "" })
  let endpoint = "/discord/ga-replies/attachments"
  if (report.report === "1H") {
    endpoint = "/admin/primeflow-1h-reports/staff-discord/attachments"
    query.set("report_slot", report.slot)
  } else if (report.report === "delivery") {
    endpoint = "/discord-task-deliveries/attachments"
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
      {error && fallbackNames?.length ? <ul className="list-disc pl-5 text-sm">
        {fallbackNames.map((name, index) => <li key={index}>{name}</li>)}
      </ul> : null}
      {error && expanded ? <button type="button" className="text-blue-700 underline" onClick={() => void load()}>Provo përsëri</button> : null}
      {files?.length === 0 ? <p role="status">Mesazhi nuk ka më bashkëngjitje.</p> : null}
      {files?.length ? <DiscordAttachmentFiles files={files} requestUrl={requestUrl} /> : null}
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

function DiscordFilePreview({ file, requestUrl }: { file: DiscordFile; requestUrl?: string }) {
  const { apiFetch } = useAuth()
  const [document, setDocument] = React.useState<DocumentPreview | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [sheetIndex, setSheetIndex] = React.useState(0)
  const kind = mediaKind(file, requestUrl)

  React.useEffect(() => {
    if (kind !== "document" || !requestUrl) return
    const controller = new AbortController()
    let objectUrl: string | undefined
    async function load() {
      try {
        const response = await apiFetch(`${requestUrl}&attachment_id=${attachmentId(file.url)}`, { signal: controller.signal })
        if (!response.ok) {
          const body = await response.json().catch(() => null)
          throw new Error(typeof body?.detail === "string" ? body.detail : "Pamja paraprake nuk u ngarkua.")
        }
        if (response.headers.get("content-type")?.startsWith("application/pdf")) {
          const blob = await response.blob()
          if (controller.signal.aborted) return
          objectUrl = URL.createObjectURL(blob)
          setDocument({ kind: "pdf", url: objectUrl })
        } else {
          const data = await response.json() as DocumentPreview
          if (!controller.signal.aborted) setDocument(data)
        }
      } catch (err) {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Pamja paraprake nuk u ngarkua.")
      }
    }
    void load()
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [apiFetch, file.url, kind, requestUrl])

  const mediaError = () => setError("Skedari nuk u hap. Rihap listën për të rifreskuar lidhjen.")
  if (error) return <p role="status" className="text-sm">{error}</p>
  if (kind === "image") {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={file.url} alt={file.filename} referrerPolicy="no-referrer" onError={mediaError} className="mx-auto max-h-[65vh] max-w-full rounded object-contain" />
  }
  if (kind === "video") return <video src={file.url} controls preload="metadata" onError={mediaError} className="mx-auto max-h-[65vh] max-w-full" />
  if (kind === "audio") return <audio src={file.url} controls preload="metadata" onError={mediaError} className="w-full" />
  if (!document) return <p role="status" className="text-sm">Duke hapur pamjen paraprake…</p>
  if (document.kind === "pdf") return <iframe title={file.filename} src={document.url} className="h-[66vh] w-full rounded border" />
  return <div className="min-w-0 space-y-2">
    {document.kind === "text" ? <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap break-words rounded border p-3 text-sm">
      {document.text || "Skedari nuk përmban tekst të lexueshëm."}
    </pre> : <>
      {document.sheets.length > 1 && <label className="flex flex-wrap items-center gap-2 text-sm">Fleta
        <select className="min-h-8 rounded border bg-background px-2" value={sheetIndex} onChange={(event) => setSheetIndex(Number(event.target.value))}>
          {document.sheets.map((sheet, index) => <option key={index} value={index}>{sheet.name}</option>)}
        </select>
      </label>}
      <div role="region" aria-label="Përmbajtja e tabelës" tabIndex={0} className="max-h-[56vh] overflow-auto rounded border">
        <table className="min-w-full border-collapse text-sm"><tbody>
          {document.sheets[sheetIndex]?.rows.map((row, index) => <tr key={index}>
            {row.map((cell, column) => <td key={column} className="whitespace-pre-wrap border px-2 py-1">{cell}</td>)}
          </tr>)}
        </tbody></table>
      </div>
    </>}
    {document.truncated && <p className="text-sm text-muted-foreground">Pamje e pjesshme. Shkarko skedarin për përmbajtjen e plotë.</p>}
  </div>
}
