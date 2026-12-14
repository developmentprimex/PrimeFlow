"""Receive-only Discord recorder for scheduled internal PrimeFlow meetings."""
import logging
import os
import uuid
from datetime import date
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import tasks
from dotenv import dotenv_values

from app.config import settings
from app.services.discord_recorder_channels import recorder_voice_channel
from discord_ai_agent_bot import AIAgentBot
from discord_logging import worker_logging
from discord_meeting_control import release_accepts_meetings, require_control
from discord_voice_meetings import PREFIX, MeetingCaptureCoordinator, identity

APP_ID = 1577239106864291891
RECORDER = "tak_int"
LABEL = "Mira Takime Interne"
log = logging.getLogger("primeflow.discord.tak_int")


class TakIntCapture(MeetingCaptureCoordinator):
    async def tick(self, now):
        if self.active or not release_accepts_meetings():
            return
        await self.cleanup_idle_voice()
        guild = self.bot.get_guild(int(settings.DISCORD_GUILD_ID))
        channel = guild.get_channel(int(recorder_voice_channel(RECORDER))) if guild else None
        if not isinstance(channel, discord.VoiceChannel):
            return
        plan = await self.bot.bridge(PREFIX + "/tak-int/plan", {})
        if plan is None:
            return
        actor = {
            "guild_id": str(guild.id),
            "voice_channel_id": str(channel.id),
            "channel_id": settings.DISCORD_MEETING_CONTROL_CHANNEL_ID,
            "discord_user_id": settings.DISCORD_TAK_INT_OWNER_DISCORD_ID,
        }
        await self.begin(actor=actor, guild=guild, voice=channel, request_id=plan["request_id"],
                         title=plan["title"], department_id=plan["department_id"], notify=None,
                         tak_int_recording_id=plan["recording_id"])


class TakIntBot(AIAgentBot):
    voice_recorder = RECORDER
    display_name = LABEL
    status_file = Path(__file__).with_name(".discord-tak-int-status.json")

    def create_capture(self):
        return TakIntCapture(self)

    async def setup_hook(self):
        if self.user.id != APP_ID:
            raise ValueError("The token must belong to Mira Takime Interne.")
        guild = discord.Object(id=int(settings.DISCORD_GUILD_ID))
        group = app_commands.Group(name="tak-int", description="Kontrollo regjistrimin TAK INT")

        @group.command(name="fillo", description="Fillo regjistrimin për një takim intern")
        async def start(interaction: discord.Interaction, meeting_id: str, data: str, konfirmo: bool = False):
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                require_control(interaction)
                result = await self.bridge(PREFIX + "/tak-int/manual/start", {
                    **identity(interaction), "meeting_id": str(uuid.UUID(meeting_id)),
                    "date": date.fromisoformat(data).isoformat(), "confirm_overlap": konfirmo,
                })
                message = f"TAK INT · {result['status']}"
                if result["status"] == "conflict":
                    choices = "\n".join(f"{item['title']} · {item['meeting_id']}" for item in result["meetings"])
                    message = f"{result['message']}\n{choices}\nPër nisje të zgjedhur përdor konfirmo: true."[:1900]
                await interaction.followup.send(message, ephemeral=True)
            except Exception as exc:
                await interaction.followup.send(self.error_message(exc), ephemeral=True)

        @group.command(name="mbaro", description="Ndalo regjistrimin aktiv TAK INT")
        async def stop(interaction: discord.Interaction):
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                require_control(interaction)
                result = await self.bridge(PREFIX + "/tak-int/manual/stop", identity(interaction))
                message = result.get("message") or ("Kërkesa për ndalim u dërgua." if result["status"] != "Idle" else "TAK INT është i lirë.")
                await interaction.followup.send(message, ephemeral=True)
            except Exception as exc:
                await interaction.followup.send(self.error_message(exc), ephemeral=True)

        self.tree.add_command(group, guild=guild)
        await self.tree.sync(guild=guild)
        self.watch_capture.start()

    @tasks.loop(seconds=5)
    async def watch_capture(self):
        if self.meeting_capture.gateway_reconnecting:
            return
        try:
            await self.meeting_capture.tick(discord.utils.utcnow())
        except Exception as exc:
            log.warning("TAK INT capture check failed: %s", type(exc).__name__)

    @watch_capture.before_loop
    async def before_watch_capture(self):
        await self.wait_until_ready()

    async def refresh_capture_status(self, event):
        await self.meeting_capture.gateway_reconnected(event)
        await self.meeting_capture.cleanup_idle_voice()
        await self.verify_release()
        self.publish_status()

    async def on_ready(self):
        await self.refresh_capture_status('ready')

    async def on_resumed(self):
        await self.refresh_capture_status('resumed')

    async def verify_release(self):
        if not os.getenv("PRIMEFLOW_MIRA_RELEASE_PROBE"):
            return
        guild = self.get_guild(int(settings.DISCORD_GUILD_ID))
        control = guild.get_channel(int(settings.DISCORD_MEETING_CONTROL_CHANNEL_ID)) if guild else None
        if not isinstance(control, discord.TextChannel) or not control.permissions_for(guild.me).view_channel:
            raise ValueError("Mira Takime Interne must see mira-kontrolli.")
        await self.meeting_capture.preflight()
        self.release_checks.update(panel_ready=True, voice_ready=True)


def configured_token():
    path = Path(os.getenv("DISCORD_TAK_INT_ENV_FILE", r"C:\PrimeFlowOps\MiraTakimeInterne\.env"))
    private = dotenv_values(path, interpolate=False) if path.is_file() else {}
    token = os.getenv("DISCORD_TAK_INT_BOT_TOKEN") or private.get("DISCORD_TAK_INT_BOT_TOKEN")
    if not all((token, settings.DISCORD_TAK_INT_ENABLED, settings.DISCORD_MEETING_NOTES_ENABLED, settings.DISCORD_GUILD_ID,
                settings.DISCORD_MEETING_CONTROL_CHANNEL_ID, settings.DISCORD_TAK_INT_OWNER_DISCORD_ID,
                settings.DISCORD_TAK_INT_VOICE_CHANNEL_ID)):
        raise ValueError("Configure the TAK INT recorder, owner, voice and control channels.")
    if settings.DISCORD_TAK_INT_VOICE_CHANNEL_ID in {
        recorder_voice_channel(name) for name in ("primary", "ai_agent", "px_jav_short")
    }:
        raise ValueError("TAK INT requires a dedicated Discord voice channel.")
    return token


if __name__ == "__main__":
    token = configured_token()
    with worker_logging():
        TakIntBot().run(token, log_handler=None)
