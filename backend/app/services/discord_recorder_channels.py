from app.config import settings

VOICE_CHANNEL_SETTINGS = {
    'primary': 'DISCORD_1H_VOICE_CHANNEL_ID',
    'ai_agent': 'DISCORD_AI_AGENT_VOICE_CHANNEL_ID',
    'px_jav_short': 'DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID',
    'tak_int': 'DISCORD_TAK_INT_VOICE_CHANNEL_ID',
}

PX_JAV_SHORT = 'PX JAV SHORT'
PX_JAV_SHORT_BOT = 'Mira Javor Short'
PX_JAV_SHORT_COMMAND = 'px-jav-short'


def recorder_voice_channel(recorder):
    return getattr(settings, VOICE_CHANNEL_SETTINGS[recorder])
