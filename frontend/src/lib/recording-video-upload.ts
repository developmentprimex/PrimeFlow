import { RecordingUploader, type RecordingApiFetch, type RecordingManifest, type RecordingRegistration } from "./recording-outbox"

const VIDEO_CHUNK_BYTES = 4 * 1024 * 1024

export function uploadVideoMime(file: File) {
  if (/\.mp4$/i.test(file.name)) return "video/mp4"
  if (/\.webm$/i.test(file.name)) return "video/webm"
  return null
}

export function createVideoUploader(file: File, userId: string, registration: RecordingRegistration,
                                    apiFetch: RecordingApiFetch, progress: (value: number) => void) {
  const id = crypto.randomUUID()
  const manifest: RecordingManifest = {
    id, userId, title: registration.title, registration,
    stopped: true, count: Math.ceil(file.size / VIDEO_CHUNK_BYTES), bytes: file.size,
    acknowledged: 0, uploadedBytes: 0,
  }

  // Read one range from the original file at a time. Retry keeps the same ID and byte offset.
  return new RecordingUploader(id, {
    get: async () => manifest,
    next: async () => file.slice(manifest.uploadedBytes, manifest.uploadedBytes + VIDEO_CHUNK_BYTES),
    acknowledge: async (_id, bytes) => {
      manifest.acknowledged++
      manifest.uploadedBytes += bytes
      progress(manifest.uploadedBytes / manifest.bytes)
    },
    remove: async () => {},
  }, apiFetch, () => {})
}
