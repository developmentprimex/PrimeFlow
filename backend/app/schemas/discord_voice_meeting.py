import uuid
from typing import Annotated, Literal
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

VoiceRecorder = Literal['primary', 'ai_agent', 'px_jav_short', 'tak_int']

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class VoiceActor(StrictModel):
    discord_user_id: str = Field(pattern=r'^\d{1,32}$')
    guild_id: str = Field(pattern=r'^\d{1,32}$')
    channel_id: str = Field(pattern=r'^\d{1,32}$')
    voice_channel_id: str | None = Field(default=None, pattern=r'^\d{1,32}$')

class VoiceStart(VoiceActor):
    recorder: VoiceRecorder = 'primary'
    # Discord interaction ID, or a scheduled 1H / AI Agent slot with an optional retry suffix.
    request_id: str = Field(pattern=r'^(\d{1,32}|auto(1h|ai)-\d{12}(-\d)?|[0-9a-f]{32})$')
    instance_id: uuid.UUID
    capture_token: str = Field(min_length=32, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    department_id: uuid.UUID | None = None
    tak_int_recording_id: uuid.UUID | None = None

class ControlScope(StrictModel):
    guild_id: str = Field(pattern=r'^\d{1,32}$')
    channel_id: str = Field(pattern=r'^\d{1,32}$')


class MeetingQuestion(StrictModel):
    discord_user_id: str = Field(pattern=r'^\d{1,32}$')
    guild_id: str = Field(pattern=r'^\d{1,32}$')
    question: str = Field(min_length=3, max_length=500)

class Worker(StrictModel):
    capture_token: str = Field(min_length=32, max_length=128)
    instance_id: uuid.UUID

class RecordingNotice(Worker):
    at: AwareDatetime

class Finish(Worker):
    segment_count: int = Field(ge=0)
    partial: bool = False
    observed_discord_members: list[Annotated[str, Field(pattern=r'^\d{1,32}$')]] | None = Field(
        default=None, max_length=1000,
    )

class SegmentMeta(Worker):
    sequence: int = Field(ge=0)
    speaker_id: str = Field(pattern=r'^\d{1,32}$')
    speaker_name: str = Field(min_length=1, max_length=100)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

class Interrupt(Worker):
    reason: str = Field(max_length=60, pattern=r'^[a-z_]+$')

class DeliveryAck(StrictModel):
    delivery_token: uuid.UUID
    message_ids: list[str] = Field(max_length=10)

class DeliveryClaim(StrictModel):
    recorder: VoiceRecorder = 'primary'
