"""Receive-only Mira AI Agent, isolated from the 1H recorder and Mira Host."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
import httpx
from discord import app_commands
from discord.ext import tasks
from dotenv import dotenv_values

# Keep the new bot credential outside the runner checkout so routine releases
# cannot replace it with the primary bot's Actions settings.
private_env = Path(os.environ.get('DISCORD_AI_AGENT_ENV_FILE', r'C:\PrimeFlowOps\MiraAIAgent\.env'))
if private_env.exists():
    for key, value in dotenv_values(private_env, interpolate=False).items():
        if key in {'DISCORD_AI_AGENT_BOT_TOKEN', 'DISCORD_AI_AGENT_VOICE_CHANNEL_ID', 'DISCORD_AI_AGENT_BOT_USER_ID',
                   'DISCORD_AI_AGENT_AUTO_JOIN_TIMES', 'DISCORD_AI_AGENT_AUTO_OWNER_DISCORD_ID'} and (
                       value or (key in {'DISCORD_AI_AGENT_AUTO_JOIN_TIMES', 'DISCORD_AI_AGENT_AUTO_OWNER_DISCORD_ID'} and value is not None)):
            os.environ.setdefault(key, value)
from app.config import settings
from app.services.discord_recorder_channels import recorder_voice_channel
from app.services.mira_development_name import COMMAND, MEETING_NAME, NAME
from discord_logging import worker_logging
import discord_voice_meetings as voice

log = logging.getLogger('primeflow.discord.ai_agent')
STATUS_FILE = Path(__file__).with_name('.discord-ai-agent-status.json')


def validate_configuration():
    token = settings.DISCORD_AI_AGENT_BOT_TOKEN
    if not token or not settings.DISCORD_GUILD_ID or not settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID:
        raise ValueError('Configure the AI Agent bot token, guild and voice channel.')
    if token in {settings.DISCORD_BOT_TOKEN, settings.MIRA_HOST_BOT_TOKEN}:
        raise ValueError('AI Agent must use a separate bot identity from 1H and Mira Host.')


class AIAgentBot(discord.Client):
    voice_recorder = 'ai_agent'
    command_name = COMMAND
    display_name = NAME
    start_hint = f'Hyr në kanalin zanor Zhvillim dhe përdor /{COMMAND} fillo.'

    @property
    def status_file(self):
        return STATUS_FILE

    def __init__(self):
        intents = discord.Intents.none()
        intents.guilds = True
        intents.voice_states = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none(), enable_debug_events=True)
        self.tree = app_commands.CommandTree(self)
        self.release_checks = {}
        self.meeting_capture = self.create_capture()
        self.http_bridge = httpx.AsyncClient(base_url=settings.PRIMEFLOW_API_BASE_URL.rstrip('/') + '/api/discord',
            timeout=90, headers={'X-Primeflow-Discord-Secret': settings.DISCORD_BRIDGE_SECRET or ''})
        self.admin_http = httpx.AsyncClient(base_url='https://discord.com/api/v10', timeout=30,
            headers={'Authorization': 'Bot ' + (settings.DISCORD_BOT_TOKEN or '')})
        self.primary_user_id = None

    def create_capture(self):
        return AIAgentCapture(self)

    async def bridge(self, path, payload):
        response = await self.http_bridge.post(path, json=payload)
        if response.is_error:
            try:
                detail = response.json().get('detail', 'PrimeFlow e refuzoi kërkesën.')
            except ValueError:
                detail = 'PrimeFlow nuk është i disponueshëm.'
            raise ValueError(str(detail)[:1500])
        return response.json()

    @staticmethod
    def error_message(exc):
        if isinstance(exc, ValueError):
            return str(exc)[:1800]
        log.warning('AI Agent operation failed: %s', type(exc).__name__)
        return 'Veprimi nuk u përfundua. Provo përsëri ose kontrollo gjendjen në PrimeFlow.'

    async def private_channel(self, guild_id, channel_id, user_id):
        if str(guild_id) != settings.DISCORD_GUILD_ID:
            raise ValueError('Përdor serverin Discord të PrimeFlow.')
        response = await self.admin_http.get(f'/channels/{channel_id}')
        response.raise_for_status()
        channel = response.json()
        if channel.get('guild_id') != str(guild_id) or channel.get('type') != 0 or channel.get('topic') != f'PrimeFlow personal workspace: {user_id}':
            raise ValueError('Përdor kanalin tënd personal PrimeFlow.')
        if self.primary_user_id is None:
            me = await self.admin_http.get('/users/@me')
            me.raise_for_status()
            self.primary_user_id = me.json()['id']
        basic = discord.Permissions(view_channel=True, send_messages=True, read_message_history=True).value
        primary = basic | discord.Permissions(manage_channels=True).value
        expected = [{'id': str(guild_id), 'type': 0, 'allow': '0', 'deny': str(discord.Permissions(view_channel=True).value)},
            {'id': str(user_id), 'type': 1, 'allow': str(basic), 'deny': '0'},
            {'id': self.primary_user_id, 'type': 1, 'allow': str(primary), 'deny': '0'},
            {'id': str(self.user.id), 'type': 1, 'allow': str(basic), 'deny': '0'}]
        def signature(values):
            return sorted((item['id'], item['type'], int(item['allow']), int(item['deny'])) for item in values)
        if signature(channel.get('permission_overwrites', [])) != signature(expected):
            repaired = await self.admin_http.patch(f'/channels/{channel_id}', json={'permission_overwrites': expected})
            repaired.raise_for_status()
        return await self.fetch_channel(int(channel_id))

    async def setup_hook(self):
        guild = discord.Object(id=int(settings.DISCORD_GUILD_ID))
        voice.register_meeting_commands(self, guild, name=self.command_name, label=self.display_name)
        group = self.tree.get_command(self.command_name, guild=guild)
        @group.command(name='statusi', description=f'Gjendja e regjistrimit të {self.display_name}')
        async def status(interaction: discord.Interaction):
            active = self.meeting_capture.active
            listening = active and active.get('listening') and not active.get('finishing')
            text = (f'{self.display_name} po merr shënime.' if listening
                    else f'{self.display_name} është gati. {self.start_hint}')
            await interaction.response.send_message(text, ephemeral=True)
        await self.tree.sync(guild=guild)
        self.watch_capture.start()

    @tasks.loop(seconds=15)
    async def watch_capture(self):
        try:
            if self.meeting_capture.gateway_reconnecting:
                return
            await self.meeting_capture.tick(datetime.now(ZoneInfo(settings.APP_TIMEZONE)))
            self.publish_status()
            await self.meeting_capture.panel.tick()
            await voice.deliver_meeting_results(self)
        except Exception as exc:
            log.warning('%s capture check failed: %s', self.voice_recorder, type(exc).__name__)

    @watch_capture.before_loop
    async def before_watch_capture(self):
        await self.wait_until_ready()

    async def on_socket_raw_receive(self, payload):
        try:
            event = json.loads(payload)
        except (TypeError, ValueError):
            return
        if not isinstance(event, dict):
            return
        if event.get('op') in (7, 9):
            self.meeting_capture.log_gateway_signal(event)
        if event.get('op') == 0 and event.get('t') in ('VOICE_STATE_UPDATE', 'VOICE_SERVER_UPDATE') and isinstance(event.get('d'), dict):
            await self.meeting_capture.gateway(event)

    async def on_interaction(self, interaction):
        if interaction.type != discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get('custom_id', '')
        if not custom_id.startswith(('pf:vm:', f'pf:mc:{self.voice_recorder}:')):return
        try:
            if custom_id.startswith('pf:mc:'):
                await self.meeting_capture.panel.handle(interaction)
            else:
                await voice.handle_meeting_interaction(self, interaction)
        except Exception as exc:
            if interaction.response.is_done():
                await interaction.followup.send(self.error_message(exc), ephemeral=True)
            else:
                await interaction.response.send_message(self.error_message(exc), ephemeral=True)

    def clear_status(self):
        self.release_checks = {}
        try:
            if json.loads(self.status_file.read_text(encoding='utf-8')).get('pid') == os.getpid():
                self.status_file.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass

    def publish_status(self):
        guild = self.get_guild(int(settings.DISCORD_GUILD_ID))
        channel = guild.get_channel(int(recorder_voice_channel(self.voice_recorder) or 0)) if guild else None
        if not guild or not isinstance(channel, discord.VoiceChannel) or not self.user:
            self.clear_status()
            log.error('%s is missing its configured guild or voice channel', self.display_name)
            return
        permissions = channel.permissions_for(guild.me)
        voice_permissions = {name: bool(getattr(permissions, name)) for name in ('view_channel', 'connect', 'send_messages')}
        status = {'ready': all(voice_permissions.values()), 'pid': os.getpid(), 'bot_user_id': str(self.user.id),
            'guild_id': str(guild.id), 'voice_channel_id': str(channel.id), 'voice_channel_name': channel.name,
            'permissions': voice_permissions, 'connected_at': datetime.now(timezone.utc).isoformat(),
            'commands_configured': True, 'recording_enabled': True,
            'auto_join_times': settings.DISCORD_AI_AGENT_AUTO_JOIN_TIMES if self.voice_recorder == 'ai_agent' else '',
            'auto_join_timezone': settings.APP_TIMEZONE,
            'recording': bool(self.meeting_capture.active and self.meeting_capture.active.get('listening') and not self.meeting_capture.active.get('finishing'))}
        status.update(self.release_checks)
        temporary = self.status_file.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(status, ensure_ascii=False), encoding='utf-8')
        temporary.replace(self.status_file)
        log.info('%s connected; voice permissions ready=%s', self.display_name, status['ready'])

    async def refresh_display_name(self):
        guild = self.get_guild(int(settings.DISCORD_GUILD_ID))
        member = guild.me if guild else None
        if member and member.display_name != self.display_name:
            try:
                await member.edit(nick=self.display_name)
            except discord.HTTPException as exc:
                log.warning('Could not set the server nickname for %s: HTTP %s', NAME, exc.status)
        if self.voice_recorder != 'ai_agent' or not guild or not settings.DISCORD_MEETING_CONTROL_CHANNEL_ID:
            return
        channel = guild.get_channel(int(settings.DISCORD_MEETING_CONTROL_CHANNEL_ID))
        if not isinstance(channel, discord.TextChannel):
            return
        old_topic = 'PrimeFlow shared meeting controls: 1H and AI Agent'
        if channel.topic == old_topic:
            try:
                response = await self.admin_http.patch(
                    f'/channels/{channel.id}', json={'topic': f'PrimeFlow shared meeting controls: 1H and {NAME}'})
                response.raise_for_status()
            except httpx.HTTPError:
                log.warning('Could not update the topic for the configured Mira control channel')

    async def on_ready(self):
        await self.meeting_capture.gateway_reconnected('ready')
        await self.meeting_capture.cleanup_idle_voice()
        self.publish_status()
        await self.verify_release()
        await self.refresh_display_name()

    async def on_resumed(self):
        await self.meeting_capture.gateway_reconnected('resumed')
        await self.meeting_capture.cleanup_idle_voice()
        self.publish_status()
        await self.verify_release()

    async def verify_release(self):
        if not os.getenv('PRIMEFLOW_MIRA_RELEASE_PROBE'):
            return
        checks = self.release_checks
        try:
            panel, voice_ready = await asyncio.wait_for(self.meeting_capture.panel.verify_release(), timeout=45)
        except Exception as exc:
            log.warning('%s release verification failed: %s', self.display_name, type(exc).__name__)
            return
        if checks is self.release_checks:
            checks.update(panel_ready=panel, voice_ready=voice_ready)
            self.publish_status()

    async def on_disconnect(self):
        self.clear_status()
        await self.meeting_capture.gateway_disconnected()

    async def close(self):
        self.clear_status()
        self.watch_capture.cancel()
        await self.meeting_capture.close()
        await self.http_bridge.aclose()
        await self.admin_http.aclose()
        await super().close()


class AIAgentCapture(voice.MeetingCaptureCoordinator):
    async def tick(self, now):
        from discord_meeting_control import release_accepts_meetings
        await self.check_presence(now)
        if not release_accepts_meetings():
            return
        slot = voice.auto_join_slot(now, settings.DISCORD_AI_AGENT_AUTO_JOIN_TIMES)
        owner = settings.DISCORD_AI_AGENT_AUTO_OWNER_DISCORD_ID
        if not owner or slot is None or slot in self.scheduled or self.active:
            return
        attempt = self.attempts.get(slot, 0) + 1
        self.attempts[slot] = attempt
        try:
            await self.auto_start(slot, owner, attempt)
            self.scheduled.add(slot)
        except Exception as exc:
            log.warning('AI Agent could not join scheduled slot %s attempt=%s: %s', slot.strftime('%H:%M'), attempt, exc)
            if attempt >= voice.AUTO_JOIN_ATTEMPTS:
                self.scheduled.add(slot)

    async def auto_start(self, slot, owner, attempt=1):
        guild, channel = self.organizer_channel(owner)
        target = guild.get_channel(int(settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID or 0))
        if not isinstance(target, discord.VoiceChannel):
            raise ValueError('Kanali zanor Zhvillim nuk u gjet.')
        actor = dict(discord_user_id=str(owner), guild_id=str(guild.id), channel_id=str(channel.id),
                     voice_channel_id=str(target.id))
        # Separate request IDs let the finalizer auto-save scheduled AI Agent notes.
        request_id = f"autoai-{slot.strftime('%Y%m%d%H%M')}" + (f'-{attempt}' if attempt > 1 else '')
        await self.begin(actor=actor, guild=guild, voice=target, request_id=request_id,
                         title=f'{MEETING_NAME} · {slot.strftime("%d.%m.%Y %H:%M")}', department_id=None, notify=channel.send)

    async def start(self, interaction, title, department_id):
        from discord_meeting_control import in_control
        if in_control(interaction):
            return await super().start(interaction,title,department_id)
        channel = getattr(getattr(interaction.user, 'voice', None), 'channel', None)
        if str(getattr(channel, 'id', '')) != settings.DISCORD_AI_AGENT_VOICE_CHANNEL_ID:
            raise ValueError(f'Hyr në kanalin zanor Zhvillim, pastaj përdor /{COMMAND} fillo.')
        await super().start(interaction, title, department_id)


if __name__ == '__main__':
    validate_configuration()
    with worker_logging():
        AIAgentBot().run(settings.DISCORD_AI_AGENT_BOT_TOKEN, log_handler=None)
