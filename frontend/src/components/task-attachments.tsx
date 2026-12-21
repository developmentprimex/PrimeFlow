"use client"

import * as React from "react"
import { toast } from "sonner"
import { useConfirm } from "@/components/providers/confirm-dialog-provider"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAuth } from "@/lib/auth"

type Attachment = { id: string; filename: string; size_bytes: number }
const MAX_FILES = 20
const MAX_SIZE = 25 * 1024 * 1024

export function TaskAttachments({ taskId }: { taskId: string }) {
  return <TaskAttachmentEditor key={taskId} taskId={taskId} />
}

function TaskAttachmentEditor({ taskId }: { taskId: string }) {
  const { apiFetch } = useAuth()
  const confirm = useConfirm()
  const endpoint = `/tasks/${encodeURIComponent(taskId)}/attachments`
  const fieldRef = React.useRef<HTMLDivElement>(null)
  const inputId = React.useId()
  const [attachments, setAttachments] = React.useState<Attachment[]>([])
  const [files, setFiles] = React.useState<File[]>([])
  const [uploading, setUploading] = React.useState(false)
  const [loading, setLoading] = React.useState(true)
  const [loadFailed, setLoadFailed] = React.useState(false)
  const [deleting, setDeleting] = React.useState<string | null>(null)

  React.useEffect(() => {
    const controller = new AbortController()
    void apiFetch(endpoint, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error()
        const items = await response.json() as Attachment[]
        if (!controller.signal.aborted) setAttachments(items)
      })
      .catch(() => { if (!controller.signal.aborted) setLoadFailed(true) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [apiFetch, endpoint])

  const addFiles = React.useCallback((incoming: File[]) => {
    const accepted = incoming.filter((file) => file.size <= MAX_SIZE)
    if (accepted.length < incoming.length) toast.error("Each file must be 25 MB or smaller.")
    if (files.length + accepted.length > MAX_FILES) toast.error(`You can upload up to ${MAX_FILES} files.`)
    setFiles((current) => [...current, ...accepted].slice(0, MAX_FILES))
  }, [files.length])

  React.useEffect(() => {
    const scope = fieldRef.current?.closest("[data-task-attachment-editor], [role='dialog']")
    if (!scope || uploading) return
    const paste = (event: Event) => {
      const clipboard = (event as ClipboardEvent).clipboardData
      const incoming = Array.from(clipboard?.files ?? [])
      if (incoming.length === 0) return
      event.preventDefault()
      event.stopPropagation()
      addFiles(incoming)
    }
    scope.addEventListener("paste", paste, true)
    return () => scope.removeEventListener("paste", paste, true)
  }, [addFiles, uploading])

  const upload = async () => {
    if (uploading || loading || files.length === 0) return
    setUploading(true)
    try {
      const body = new FormData()
      files.forEach((file) => body.append("files", file))
      const response = await apiFetch(endpoint, { method: "POST", body })
      if (!response.ok) throw new Error()
      const uploaded = await response.json() as Attachment[]
      setAttachments((current) => [...current, ...uploaded])
      setFiles([])
      toast.success("Attachments uploaded")
    } catch {
      toast.error("Failed to upload attachments. Try again.")
    } finally {
      setUploading(false)
    }
  }

  const download = async (attachment: Attachment) => {
    try {
      const response = await apiFetch(`${endpoint}/${attachment.id}`)
      if (!response.ok) throw new Error()
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement("a")
      link.href = url
      link.download = attachment.filename
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      toast.error("Failed to download attachment")
    }
  }

  const remove = async (attachment: Attachment) => {
    if (!await confirm({
      title: "Delete attachment",
      description: `Delete "${attachment.filename}"?`,
      confirmLabel: "Delete",
      variant: "destructive",
    })) return
    setDeleting(attachment.id)
    try {
      const response = await apiFetch(`${endpoint}/${attachment.id}`, { method: "DELETE" })
      if (!response.ok) throw new Error()
      setAttachments((current) => current.filter((item) => item.id !== attachment.id))
    } catch {
      toast.error("Failed to delete attachment")
    } finally {
      setDeleting(null)
    }
  }

  return (
    <div ref={fieldRef} className="space-y-2">
      <Label htmlFor={inputId}>Attachments</Label>
      <Input id={inputId} type="file" multiple disabled={uploading} onChange={(event) => {
        addFiles(Array.from(event.currentTarget.files ?? []))
        event.currentTarget.value = ""
      }} />
      <p className="text-xs text-muted-foreground">Ctrl+V to attach copied files.</p>
      {loading && <p className="text-xs text-muted-foreground">Loading attachments…</p>}
      {loadFailed && <p role="status" className="text-xs text-red-700">Failed to load existing attachments.</p>}
      {attachments.map((item) => (
        <div key={item.id} className="flex items-center justify-between gap-2 rounded-md border px-2 py-1">
          <Button type="button" variant="link" className="h-auto min-w-0 whitespace-normal break-all px-0 text-left" onClick={() => void download(item)}>
            {item.filename}
          </Button>
          <Button type="button" variant="ghost" size="sm" disabled={deleting !== null} onClick={() => void remove(item)}>
            Delete
          </Button>
        </div>
      ))}
      {files.map((file, index) => (
        <div key={`${file.name}-${index}`} className="flex items-center justify-between gap-2 rounded-md border px-2 py-1 text-sm">
          <span className="min-w-0 break-all">{file.name}</span>
          <Button type="button" variant="ghost" size="sm" disabled={uploading}
            onClick={() => setFiles((current) => current.filter((_, fileIndex) => fileIndex !== index))}>
            Remove
          </Button>
        </div>
      ))}
      {files.length > 0 && (
        <Button type="button" variant="outline" size="sm" disabled={uploading || loading} onClick={() => void upload()}>
          {uploading ? "Uploading…" : "Upload files"}
        </Button>
      )}
    </div>
  )
}
