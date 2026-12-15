import uuid
from datetime import date as Date, datetime, timezone
from fastapi import APIRouter, Depends, File, Form, UploadFile, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_db
from app.api.routers.discord_assistant import require_bot
from app.schemas.discord_voice_meeting import VoiceActor, VoiceStart, Worker, Finish, Interrupt, SegmentMeta, DeliveryAck
from app.schemas.discord_voice_meeting import ControlScope, DeliveryClaim, MeetingQuestion
from app.schemas.discord_voice_meeting import RecordingNotice, VoiceRecorder
from app.services import discord_voice_meetings as service
from app.services import tak_int_recordings
from app.services import mira_bz_followup

from app.services.discord_meeting_control import control_identity

router = APIRouter(dependencies=[Depends(require_bot)])


class TakIntControl(VoiceActor):
    meeting_id: uuid.UUID | None = None
    date: Date | None = None
    confirm_overlap: bool = False


@router.post('/bz-delivery/claim')
async def claim_bz_delivery(db: AsyncSession = Depends(get_db)):
    return {"jobs": await mira_bz_followup.claim_discord(db)}


@router.post('/bz-delivery/{claim}/ack')
async def acknowledge_bz_delivery(claim: uuid.UUID, db: AsyncSession = Depends(get_db)):
    await mira_bz_followup.acknowledge_discord(db, claim)
    return {"ok": True}


@router.post('/tak-int/plan')
async def tak_int_plan(db: AsyncSession = Depends(get_db)):
    command = await tak_int_recordings.worker_plan(db, datetime.now(timezone.utc))
    await db.commit()
    return command


@router.post('/tak-int/manual/{action}')
async def tak_int_manual(action: str, payload: TakIntControl, db: AsyncSession = Depends(get_db)):
    from app.api.routers.ga_assistant import ensure_assistant_user

    _, user = await control_identity(db, payload)
    ensure_assistant_user(user)
    if action == 'start' and payload.meeting_id and payload.date:
        state = await tak_int_recordings.manual_start(
            db, payload.meeting_id, payload.date, datetime.now(timezone.utc), confirm_overlap=payload.confirm_overlap,
        )
    elif action == 'stop' and bool(payload.meeting_id) == bool(payload.date):
        state = await tak_int_recordings.manual_stop(db, payload.meeting_id, payload.date)
    else:
        raise HTTPException(422, 'Përdor start ose stop me ID-në dhe datën e takimit.')
    await db.commit()
    return state


@router.post('/ask')
async def ask(payload: MeetingQuestion, db: AsyncSession = Depends(get_db)):
    from app.services.mira_meeting_search import ask_meetings

    return await ask_meetings(db, payload)

@router.post('/control/{recorder}/status')
async def control_status(recorder: VoiceRecorder, payload: ControlScope, db: AsyncSession = Depends(get_db)):
    from app.services.discord_meeting_control import panel_state
    return await panel_state(db, payload, recorder)

@router.post('/start')
async def start(payload: VoiceStart, db: AsyncSession = Depends(get_db)):
    return await service.start_session(db, payload)

@router.post('/{session_id}/detail')
async def detail(session_id: uuid.UUID, payload: VoiceActor, db: AsyncSession = Depends(get_db)):
    row, _ = await service.authorize_session(db, payload, session_id, operation='read')
    return service.view(row)

@router.post('/{session_id}/authorize-stop')
async def authorize_stop(session_id: uuid.UUID, payload: VoiceActor, db: AsyncSession = Depends(get_db)):
    return await service.authorize_stop(db, payload, session_id)

@router.post('/{session_id}/listening')
async def listening(session_id: uuid.UUID, payload: Worker, db: AsyncSession = Depends(get_db)):
    return await service.transition_session(db, session_id, payload, 'LISTENING')


@router.post('/{session_id}/recording-notice')
async def recording_notice(session_id: uuid.UUID, payload: RecordingNotice, db: AsyncSession = Depends(get_db)):
    session = await service.worker_row(db, session_id, payload)
    if session.recorder != tak_int_recordings.RECORDER or session.status != "STARTING" or session.stop_authorized:
        raise HTTPException(409, "Regjistrimi TAK INT nuk është në nisje.")
    session.recording_notice_at = session.recording_notice_at or payload.at
    await db.commit()
    return {"recording_notice_at": session.recording_notice_at.isoformat()}

@router.post('/{session_id}/heartbeat')
async def heartbeat(session_id: uuid.UUID, payload: Worker, db: AsyncSession = Depends(get_db)):
    return await service.transition_session(db, session_id, payload, 'HEARTBEAT')


@router.post('/{session_id}/disconnected')
async def disconnected(session_id: uuid.UUID, payload: Worker, db: AsyncSession = Depends(get_db)):
    return await service.transition_session(db, session_id, payload, 'DISCONNECTED')

@router.post('/{session_id}/interrupt')
async def interrupt(session_id: uuid.UUID, payload: Interrupt, db: AsyncSession = Depends(get_db)):
    return await service.transition_session(db, session_id, payload, 'INTERRUPTED')

@router.post('/{session_id}/finish')
async def finish(session_id: uuid.UUID, payload: Finish, db: AsyncSession = Depends(get_db)):
    return await service.finish_session(db, session_id, payload)

@router.post('/{session_id}/save')
async def save(session_id: uuid.UUID, payload: VoiceActor, db: AsyncSession = Depends(get_db)):
    return await service.save_notes(db, payload, session_id)

@router.post('/{session_id}/segments')
async def segment(session_id: uuid.UUID, capture_token: str = Form(...), instance_id: uuid.UUID = Form(...),
    sequence: int = Form(...), speaker_id: str = Form(...), speaker_name: str = Form(...),
    start_ms: int = Form(...), end_ms: int = Form(...), file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    from pydantic import ValidationError
    try:
        payload=SegmentMeta(capture_token=capture_token,instance_id=instance_id,sequence=sequence,
            speaker_id=speaker_id,speaker_name=speaker_name,start_ms=start_ms,end_ms=end_ms)
    except ValidationError:
        raise HTTPException(422,'Të dhënat e segmentit nuk janë të vlefshme.') from None
    await service.worker_row(db,session_id,payload)
    await db.rollback()
    data=bytearray()
    try:
        while chunk:=await file.read(65536):
            data.extend(chunk)
            if len(data)>2_000_000:raise HTTPException(413,'Segmenti është shumë i madh.')
    finally:await file.close()
    try:return await service.receive_segment(db,session_id,payload,bytes(data))
    except ValueError:raise HTTPException(422,'Audioja nuk është WAV i vlefshëm.') from None

@router.post('/delivery/claim')
async def claim(payload: DeliveryClaim, db: AsyncSession = Depends(get_db)):
    return await service.claim_deliveries(db, recorder=payload.recorder)

@router.post('/{session_id}/delivery/ack')
async def ack(session_id: uuid.UUID, payload: DeliveryAck, db: AsyncSession = Depends(get_db)):
    return await service.ack_delivery(db,session_id,payload)
