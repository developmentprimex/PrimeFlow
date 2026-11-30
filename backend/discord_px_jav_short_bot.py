"""Receive-only recorder for the Weekly Planner Short meeting."""
import os
from pathlib import Path

from dotenv import dotenv_values

from discord_ai_agent_bot import AIAgentBot
from app.config import settings
from app.services.discord_recorder_channels import (
    PX_JAV_SHORT_BOT, PX_JAV_SHORT_COMMAND, recorder_voice_channel,
)
from discord_logging import worker_logging
from discord_meeting_control import require_control
from discord_voice_meetings import MeetingCaptureCoordinator


class PlannerShortCapture(MeetingCaptureCoordinator):
    async def tick(self, now):
        await self.check_presence(now)

    async def start(self, interaction, title, department_id):
        require_control(interaction)
        await super().start(interaction, title, department_id)

    async def stop(self, interaction, session_id=None):
        require_control(interaction)
        await super().stop(interaction, session_id)


class PlannerShortBot(AIAgentBot):
    voice_recorder = 'px_jav_short'
    command_name = PX_JAV_SHORT_COMMAND
    display_name = PX_JAV_SHORT_BOT
    start_hint = f'Përdor /{PX_JAV_SHORT_COMMAND} fillo te mira-kontrolli.'
    status_file = Path(__file__).with_name('.discord-px-jav-short-status.json')

    def create_capture(self):
        return PlannerShortCapture(self)


def configured_token():
    path = Path(os.environ.get('DISCORD_PX_JAV_SHORT_ENV_FILE', r'C:\PrimeFlowOps\MiraPxJavShort\.env'))
    private = dotenv_values(path, interpolate=False) if path.is_file() else {}
    token = os.environ.get('DISCORD_PX_JAV_SHORT_BOT_TOKEN') or private.get('DISCORD_PX_JAV_SHORT_BOT_TOKEN')
    channel = recorder_voice_channel('px_jav_short')
    if not all((token, settings.DISCORD_MEETING_NOTES_ENABLED, settings.DISCORD_GUILD_ID,
                settings.DISCORD_MEETING_CONTROL_CHANNEL_ID, channel)):
        raise ValueError('Configure the PX JAV SHORT token, recording, guild, control and voice channels.')
    if token in {settings.DISCORD_BOT_TOKEN, settings.MIRA_HOST_BOT_TOKEN, settings.DISCORD_AI_AGENT_BOT_TOKEN}:
        raise ValueError('PX JAV SHORT requires an independent Discord application.')
    if channel in {recorder_voice_channel('primary'), recorder_voice_channel('ai_agent')}:
        raise ValueError('PX JAV SHORT requires its own voice channel.')
    return token


if __name__ == '__main__':
    token = configured_token()
    with worker_logging():
        PlannerShortBot().run(token, log_handler=None)
