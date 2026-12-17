"""Transcribe private recording segments with the Soniox Async API."""
import asyncio
import json
import logging
from uuid import UUID

import httpx


logger = logging.getLogger(__name__)
BASE_URL = 'https://api.soniox.com/v1/'
MODEL = 'stt-async-v6'
POLL_INTERVAL = 2
PENDING_STATUSES = {'queued', 'processing', 'downloading', 'transcribing'}


async def _delete(client: httpx.AsyncClient, path: str) -> None:
    try:
        response = await client.delete(path, timeout=5)
        if response.status_code != 404:
            response.raise_for_status()
    except httpx.HTTPError as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning('Soniox cleanup failed for %s (HTTP %s)', path, status)


async def transcribe(wav: bytes, *, api_key: str, context: str | None = None, language_hint: str | None, timeout: int) -> dict:
    payload = {'model': MODEL}
    if context:
        payload['context'] = context
    if language_hint:
        payload['language_hints'] = [language_hint]

    async with httpx.AsyncClient(base_url=BASE_URL, headers={'Authorization': f'Bearer {api_key}'}, timeout=30) as client:
        file_path = None
        job_path = None
        try:
            async with asyncio.timeout(timeout):
                upload = await client.post('files', files={'file': ('segment.wav', wav, 'audio/wav')})
                upload.raise_for_status()
                file_id = str(UUID(upload.json()['id']))
                file_path = f'files/{file_id}'

                job = await client.post('transcriptions', json={**payload, 'file_id': file_id})
                job.raise_for_status()
                job_data = job.json()
                job_path = f"transcriptions/{UUID(job_data['id'])}"
                status = job_data['status']
                while status in PENDING_STATUSES:
                    await asyncio.sleep(POLL_INTERVAL)
                    job = await client.get(job_path)
                    # Keep polling the existing job when the status endpoint is temporarily unavailable.
                    if job.status_code == 429 or job.status_code >= 500:
                        continue
                    job.raise_for_status()
                    job_data = job.json()
                    status = job_data['status']
                if status != 'completed':
                    logger.warning('Soniox transcription ended with status %s (error type: %s)',
                        status, job_data.get('error_type'))
                    raise ValueError('meeting_provider_failed')

                transcript = await client.get(f'{job_path}/transcript')
                transcript.raise_for_status()
                result = transcript.json()
                if not isinstance(result, dict):
                    raise ValueError('invalid_transcript')
                return result
        except httpx.HTTPStatusError as exc:
            logger.warning('Soniox transcription request failed (HTTP %s)', exc.response.status_code)
            raise ValueError('meeting_provider_failed') from None
        except (httpx.RequestError, TimeoutError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
            logger.warning('Soniox transcription request failed (%s)', type(exc).__name__)
            raise ValueError('meeting_provider_failed') from None
        finally:
            if job_path:
                await _delete(client, job_path)
            if file_path:
                await _delete(client, file_path)
