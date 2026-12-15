"""Silent staff meetings controlled by the existing Discord bot."""
import asyncio
import base64
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from contextlib import suppress
import discord
from discord import app_commands
from discord.ext import tasks
from app.config import settings
from app.services.mira_development_name import MEETING_NAME, NAME
from app.services.discord_recorder_channels import PX_JAV_SHORT, PX_JAV_SHORT_BOT, VOICE_CHANNEL_SETTINGS
from discord_voice_client import VoiceCaptureClient, VOICE_DIR
from discord_voice_ui import meeting_view, result_message, send_durable

PREFIX='/bot/voice-meetings'
log=logging.getLogger('primeflow.discord.voice')
# Mira leaves this long after the last person left (a quick rejoin keeps her),
# or when nobody arrived this long after she joined.
EMPTY_AFTER_LAST_LEFT=30
EMPTY_BEFORE_ANYONE_CAME=600
MORNING_REJOIN='08:10'
# A failed voice connection is retried within the slot's join window; one attempt
# takes at most ~40 s (preflight + ready), so three fit before the window closes.
AUTO_JOIN_WINDOW=timedelta(minutes=4)
AUTO_JOIN_ATTEMPTS=3
GATEWAY_RECONNECT_SECONDS = 15


def auto_join_slot(now,times):
    """The weekday 1H join time whose join window contains now, else None."""
    if now.weekday()>=5:return None
    for item in filter(None,(part.strip() for part in (times or '').split(','))):
        hour,minute=map(int,item.split(':'))
        slot=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
        if slot<=now<slot+AUTO_JOIN_WINDOW:return slot
    return None


def identity(interaction):
    channel=getattr(getattr(interaction.user,'voice',None),'channel',None)
    return dict(discord_user_id=str(interaction.user.id),guild_id=str(interaction.guild_id),
        channel_id=str(interaction.channel_id),voice_channel_id=str(channel.id) if channel else None)


class MeetingCaptureCoordinator:
    def __init__(self,bot):
        self.bot=bot;self.active=None;self.lock=asyncio.Lock();self.finalization=None;self.background=set()
        self.scheduled=set()  # 1H slots joined or given up by this process
        self.attempts={}  # failed join attempts per 1H slot
        from discord_meeting_control import MeetingControlPanel
        self.panel=MeetingControlPanel(self)

    async def preflight(self):
        process=await asyncio.create_subprocess_exec(settings.DISCORD_VOICE_NODE_BINARY,str(VOICE_DIR/'worker.mjs'),'--check',
            cwd=str(VOICE_DIR),env=VoiceCaptureClient.child_env(),stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
        try:output,_=await asyncio.wait_for(process.communicate(),20)
        except asyncio.TimeoutError:
            process.kill();await process.wait();raise ValueError('Shërbimi i audios nuk u nis.') from None
        if process.returncode or b'"voice_ready":true' not in output:raise ValueError('Shërbimi i audios nuk është gati.')

    async def start(self,interaction,title,department_id):
        from discord_meeting_control import in_control
        if in_control(interaction):
            return await self.panel.start(interaction,title,department_id)
        channel=getattr(getattr(interaction.user,'voice',None),'channel',None)
        if not isinstance(channel,discord.VoiceChannel):raise ValueError('Hyr në një voice channel të zakonshëm.')
        await self.bot.private_channel(interaction.guild_id,interaction.channel_id,interaction.user.id)
        async def notify(*args,**kwargs):
            return await interaction.followup.send(*args,**kwargs,wait=True)
        await self.begin(actor=identity(interaction),guild=interaction.guild,voice=channel,
            request_id=str(interaction.id),title=title,department_id=department_id,notify=notify)

    async def begin(self,*,actor,guild,voice,request_id,title,department_id,notify,tak_int_recording_id=None,
                    arrival_timeout=EMPTY_BEFORE_ANYONE_CAME):
        from discord_meeting_control import release_accepts_meetings
        if not release_accepts_meetings():
            raise ValueError('Mira po kontrollohet pas përditësimit. Provo pas pak.')
        channel=voice
        async with self.lock:
            if self.active:raise ValueError('Një takim po dëgjohet tashmë.')
            permissions=channel.permissions_for(guild.me)
            if not all((permissions.view_channel,permissions.connect,permissions.send_messages)):
                raise ValueError('Mira ka nevojë për View Channel, Connect dhe Send Messages.')
            await self.preflight()
            worker={'capture_token':secrets.token_urlsafe(32),'instance_id':str(uuid.uuid4())}
            recorder = getattr(self.bot, 'voice_recorder', 'primary')
            recorder_label = NAME if recorder == 'ai_agent' else 'Mira'
            channel_label = MEETING_NAME if recorder == 'ai_agent' else channel.name
            if recorder == 'px_jav_short':
                recorder_label, channel_label = PX_JAV_SHORT_BOT, PX_JAV_SHORT
            row=await self.bot.bridge(PREFIX+'/start',{**actor,**worker,
                'recorder':recorder,
                'request_id':request_id,'title':(title or f'{channel_label} · {datetime.now().strftime("%d.%m.%Y %H:%M")}')[:200],
                'department_id':department_id,
                **({'tak_int_recording_id': tak_int_recording_id} if tak_int_recording_id else {})})
            active={'id':row['id'],'worker':worker,'actor':actor,'capture':None,
                'partial':False,'heartbeat':None,'finishing':False,'voice_channel':channel,
                'listening':False,'seen_people':False,'empty_since':None,'arrival_timeout':arrival_timeout}
            if recorder == 'primary' and request_id.startswith('auto1h-'):
                active['observed_members'] = set()
            self.active=active
            try:
                # A visible notice is a prerequisite, never a best-effort afterthought.
                if recorder == 'tak_int':
                    active['notice'] = await channel.send(
                        'Mira Takime Interne po regjistron dhe transkripton këtë takim. '
                        'Transkripti dhe shënimet ruhen te takimi në PrimeFlow.',
                        allowed_mentions=discord.AllowedMentions.none())
                    await self.bot.bridge(PREFIX+f"/{row['id']}/recording-notice",
                                          {**worker, 'at': active['notice'].created_at.isoformat()})
                else:
                    await channel.send(f'{recorder_label} po merr shënime për këtë takim. Nuk do të flasë.',allowed_mentions=discord.AllowedMentions.none())
                if active['finishing'] or self.active is not active:raise ValueError('Nisja e takimit u anulua.')
                if recorder == 'tak_int':
                    state = await self.bot.bridge(PREFIX+f"/{row['id']}/heartbeat", worker)
                    if state.get('stop_authorized'):
                        raise ValueError('Regjistrimi TAK INT u anulua para nisjes.')
                active['heartbeat']=asyncio.create_task(self.heartbeat(active))
                async def upload(message):await self.upload(active,message)
                async def interrupted(reason):await self.interrupt(reason)
                capture=VoiceCaptureClient(self.send_voice_gateway,upload,interrupted);active['capture']=capture
                await capture.start(session_id=row['id'],instance_id=worker['instance_id'],guild_id=actor['guild_id'],
                    channel_id=channel.id,bot_user_id=self.bot.user.id,node=settings.DISCORD_VOICE_NODE_BINARY)
                if active['finishing'] or self.active is not active:raise ValueError('Nisja e takimit u anulua.')
                await self.bot.bridge(PREFIX+f"/{row['id']}/listening",worker)
                row['status']='LISTENING';active['listening']=True
                if arrival_timeout != EMPTY_BEFORE_ANYONE_CAME:
                    await self.check_presence(datetime.now(ZoneInfo(settings.APP_TIMEZONE)))
                self.observe_members(active)
                if recorder != 'tak_int':
                    active['notice']=await notify('Mira po dëgjon në heshtje.',view=meeting_view(row))
            except Exception:
                if active['capture']:
                    with suppress(Exception):await active['capture'].close()
                if active['heartbeat']:active['heartbeat'].cancel()
                with suppress(Exception):await self.bot.bridge(PREFIX+f"/{row['id']}/interrupt",{**worker,'reason':'startup_failed'})
                if recorder == 'tak_int':
                    await self.update_notice(active, 'Regjistrimi TAK INT nuk u nis.')
                if self.active is active:self.active=None
                raise

    async def heartbeat(self,active):
        # The API expires a session after 60 s without a heartbeat; three missed
        # 10 s beats in a row still fit inside that window.
        failures=0
        try:
            while self.active is active:
                await asyncio.sleep(10)
                try:
                    state=await self.bot.bridge(PREFIX+f"/{active['id']}/heartbeat",active['worker']);failures=0
                    if isinstance(state,dict) and state.get('stop_authorized') and not active['finishing']:
                        await self.end(active);return
                except asyncio.CancelledError:raise
                except Exception:
                    failures+=1
                    if failures>=3:await self.interrupt('heartbeat_failed');return
        except asyncio.CancelledError:pass

    async def upload(self,active,message):
        import httpx
        seq=message.get('sequence');speaker=message.get('speaker_id')
        if type(seq) is not int or seq<0 or not isinstance(speaker,str) or not speaker.isdigit():raise ValueError('invalid_segment')
        audio=base64.b64decode(message['audio_base64'],validate=True)
        if len(audio)>2_000_000:raise ValueError('invalid_audio_size')
        guild=self.bot.get_guild(int(active['actor']['guild_id']))
        person=guild.get_member(int(speaker)) if guild else None
        fields={**active['worker'],'sequence':str(seq),'speaker_id':speaker,
            'speaker_name':(person.display_name if person else 'Discord '+speaker)[:100],
            'start_ms':str(message['start_ms']),'end_ms':str(message['end_ms'])}
        for attempt in range(3):
            try:
                response=await self.bot.http_bridge.post(PREFIX+f"/{active['id']}/segments",data=fields,
                    files={'file':('meeting.wav',audio,'audio/wav')})
                response.raise_for_status();receipt=response.json()
                if receipt.get('status')=='ERROR':
                    # The API stored this segment as failed; a retry returns the same answer.
                    active['partial']=True;raise RuntimeError('transcription_failed')
                if receipt.get('status')!='DONE':raise ValueError('transcription_failed')
                return
            except (httpx.HTTPError,ValueError):
                if attempt==2:active['partial']=True;raise
                await asyncio.sleep(attempt+1)

    async def stop(self,interaction,session_id=None):
        active=self.active
        from discord_meeting_control import in_control, require_control
        if in_control(interaction):require_control(interaction)
        else:await self.bot.private_channel(interaction.guild_id,interaction.channel_id,interaction.user.id)
        if not active:
            if not session_id:
                latest=(await self.panel.state()).get('meeting')
                session_id=latest.get('id') if latest else None
            if not session_id:raise ValueError('Nuk ka regjistrim aktiv për të përfunduar.')
            row=await self.bot.bridge(PREFIX+f'/{session_id}/authorize-stop',identity(interaction))
            if row.get('recorder','primary')!=getattr(self.bot,'voice_recorder','primary'):
                raise ValueError('Përdor komandën e regjistruesit përkatës.')
            if row['status'] in ('STARTING','LISTENING'):
                await interaction.followup.send('Kërkesa për përfundim u dërgua. Po ndalet regjistrimi.')
            else:
                await self.leave_voice(str(interaction.guild_id))
                text=('Takimi ka përfunduar. Shënimet janë gati.' if row['status'] in ('READY','SAVED') else
                      'Takimi ka përfunduar. Shënimet po përgatiten.' if row['status']=='FINALIZING' else
                      'Regjistrimi është ndërprerë. Kontrollo shënimet e përgatitura.')
                await interaction.followup.send(text)
            return
        if session_id and session_id!=active['id']:
            raise ValueError('Ky takim ka përfunduar; një takim tjetër është aktiv.')
        await self.bot.bridge(PREFIX+f"/{active['id']}/authorize-stop",identity(interaction))
        if active['finishing']:
            await interaction.followup.send('Shënimet po përgatiten.');return
        await self.end(active)
        await interaction.followup.send('Dëgjimi u ndal. Po përgatis shënimet.')

    async def end(self,active):
        """Leave the voice channel and finalize; the caller has authorized the stop."""
        active['finishing']=True
        try:
            end=await active['capture'].stop() if active['capture'] else {'last_sequence':0,'partial':False}
        except Exception:
            active['partial']=True
            with suppress(Exception):await active['capture'].close()
            with suppress(Exception):await self.bot.bridge(PREFIX+f"/{active['id']}/interrupt",{**active['worker'],'reason':'stop_failed'})
            end={'last_sequence':getattr(active['capture'],'last_sequence',0),'partial':True}
        # A dead child or a resumed gateway must not leave the bot visibly in voice.
        await self.leave_voice(active['actor'].get('guild_id'))
        if getattr(self.bot, 'voice_recorder', 'primary') == 'tak_int':
            with suppress(Exception):
                await self.bot.bridge(PREFIX+f"/{active['id']}/disconnected", active['worker'])
        await self.update_notice(active,'Dëgjimi u ndal. Shënimet po përgatiten.')
        self.finalization=asyncio.create_task(self.finalize(active,end))
        self.background.add(self.finalization);self.finalization.add_done_callback(self.background.discard)

    async def auto_stop(self,reason):
        active=self.active
        if not active or active['finishing']:return
        # The organizer's own identity authorizes the stop, as if they ran /takimi mbaro.
        await self.bot.bridge(PREFIX+f"/{active['id']}/authorize-stop",active['actor'])
        await self.end(active)
        log.info('Mira left the meeting session=%s reason=%s',active['id'],reason)

    async def tick(self,now):
        """Scheduler step: watch who is in the meeting, then join the next 1H slot."""
        from discord_meeting_control import release_accepts_meetings
        await self.check_presence(now)
        if not release_accepts_meetings():
            return
        owner=settings.DISCORD_1H_AUTO_OWNER_DISCORD_ID
        slot=auto_join_slot(now,settings.DISCORD_1H_AUTO_JOIN_TIMES)
        if self.active and slot and slot.strftime('%H:%M') == MORNING_REJOIN:
            # An ongoing meeting covers this slot even if it ends during the retry window.
            self.scheduled.add(slot)
        if not owner or slot is None or slot in self.scheduled or self.active:return
        attempt=self.attempts.get(slot,0)+1;self.attempts[slot]=attempt
        try:
            await self.auto_start(slot,owner,attempt)
            self.scheduled.add(slot)
        except Exception as exc:
            log.warning('MIRA_DIAGNOSTIC Mira could not join the 1H slot %s attempt=%s: %s',slot.strftime('%H:%M'),attempt,exc)
            if attempt>=AUTO_JOIN_ATTEMPTS:
                self.scheduled.add(slot)
                # The organizer hears about a 1H that is not being recorded.
                with suppress(Exception):
                    await self.organizer_channel(owner)[1].send(f'Mira nuk arriti të hyjë në 1H ({slot.strftime("%H:%M")}) pas '
                        f'{attempt} përpjekjesh. Ky takim nuk po regjistrohet.',allowed_mentions=discord.AllowedMentions.none())

    def organizer_channel(self,owner):
        guild=self.bot.get_guild(int(settings.DISCORD_GUILD_ID))
        if not guild:raise ValueError('guild_unavailable')
        shared=settings.DISCORD_MEETING_CONTROL_CHANNEL_ID
        private=(guild.get_channel(int(shared)) if isinstance(shared,str) and shared.isdigit() else None)
        private=private or next((c for c in guild.text_channels if c.topic==f'PrimeFlow personal workspace: {owner}'),None)
        if private is None:raise ValueError('organizer_private_channel_missing')
        return guild,private

    async def auto_start(self,slot,owner,attempt=1):
        guild,private=self.organizer_channel(owner)
        voice=guild.get_channel(int(settings.DISCORD_1H_VOICE_CHANNEL_ID or 0))
        if not isinstance(voice,discord.VoiceChannel):
            voice=next((c for c in guild.voice_channels if c.name.upper().startswith('1H')),None)
        if voice is None:raise ValueError('1h_voice_channel_missing')
        actor=dict(discord_user_id=str(owner),guild_id=str(guild.id),channel_id=str(private.id),voice_channel_id=str(voice.id))
        # Each attempt needs its own request id: the API replays a known id instead of starting again.
        request_id=f"auto1h-{slot.strftime('%Y%m%d%H%M')}"+(f'-{attempt}' if attempt>1 else '')
        rejoin=slot.strftime('%H:%M') == MORNING_REJOIN
        await self.begin(actor=actor,guild=guild,voice=voice,request_id=request_id,
            title=f'1H · {slot:%d.%m.%Y %H:%M}' if rejoin else None,department_id=None,notify=private.send,
            arrival_timeout=300 if rejoin else EMPTY_BEFORE_ANYONE_CAME)

    async def check_presence(self,now):
        active=self.active
        if not active:
            await self.cleanup_idle_voice();return
        if active['finishing'] or not active.get('listening'):return
        self.observe_members(active)
        if any(not member.bot for member in active['voice_channel'].members):
            active['seen_people']=True;active['empty_since']=None;return
        if active['empty_since'] is None:active['empty_since']=now
        empty=now-active['empty_since']
        if active['seen_people'] and empty>timedelta(seconds=EMPTY_AFTER_LAST_LEFT):
            await self.auto_stop('everyone_left')
        elif not active['seen_people'] and empty>=timedelta(seconds=active.get('arrival_timeout',EMPTY_BEFORE_ANYONE_CAME)):
            await self.auto_stop('nobody_came')

    @staticmethod
    def observe_members(active):
        if 'observed_members' in active and active.get('listening'):
            active['observed_members'].update(
                str(member.id) for member in active['voice_channel'].members if not member.bot
            )

    def record_voice_join(self, member, channel):
        active = self.active
        if (active and 'observed_members' in active and active.get('listening')
                and not active['finishing'] and not member.bot
                and getattr(channel, 'id', None) == active['voice_channel'].id):
            active['observed_members'].add(str(member.id))

    async def finalize(self,active,end):
        try:
            if active['capture']:await active['capture'].drain()
            attendance = {}
            if 'observed_members' in active and active.get('listening'):
                attendance['observed_discord_members'] = sorted(active['observed_members'])[:1000]
            await self.bot.bridge(PREFIX+f"/{active['id']}/finish",{**active['worker'],
                'segment_count':end['last_sequence'],'partial':bool(end['partial'] or active['partial'] or getattr(active['capture'],'failed',False)),
                **attendance})
        except Exception:
            with suppress(Exception):await self.bot.bridge(PREFIX+f"/{active['id']}/interrupt",{**active['worker'],'reason':'finalization_failed'})
        finally:
            if active.get('heartbeat'):active['heartbeat'].cancel()
            try:
                if active['capture']:await active['capture'].close()
            finally:
                if self.active is active:self.active=None

    async def interrupt(self,reason):
        active=self.active
        if not active or active['finishing']:return
        log.warning('MIRA_DIAGNOSTIC session=%s stage=capture_interrupt reason=%s',active['id'],reason)
        active['finishing']=True;active['partial']=True
        # Interrupt/leave takes precedence over every provider call.
        try:end=await active['capture'].stop() if active['capture'] else {'last_sequence':0,'partial':True}
        except Exception:
            if active['capture']:await active['capture'].close()
            end={'last_sequence':getattr(active['capture'],'last_sequence',0),'partial':True}
        with suppress(Exception):await self.bot.bridge(PREFIX+f"/{active['id']}/interrupt",{**active['worker'],'reason':'audio_interrupted'})
        await self.leave_voice(active['actor'].get('guild_id'))
        await self.update_notice(active,'Dëgjimi u ndërpre. Shënimet mund të jenë të pjesshme.')
        self.finalization=asyncio.create_task(self.finalize(active,end)) if active['capture'] else None
        if self.finalization:self.background.add(self.finalization);self.finalization.add_done_callback(self.background.discard)
        with suppress(Exception):
            if active['actor'].get('channel_id')==settings.DISCORD_MEETING_CONTROL_CHANNEL_ID:
                channel=await self.panel.channel()
            else:
                channel=await self.bot.private_channel(active['actor']['guild_id'],active['actor']['channel_id'],active['actor']['discord_user_id'])
            if not active.get('notice'):
                await channel.send('Dëgjimi u ndërpre. Shënimet mund të jenë të pjesshme.',
                                   allowed_mentions=discord.AllowedMentions.none(),silent=True)

    @property
    def gateway_reconnecting(self):
        return bool(self.active and 'gateway_reconnect_task' in self.active)

    def log_gateway_signal(self, event):
        if self.active:
            log.warning('MIRA_DIAGNOSTIC session=%s stage=gateway_signal opcode=%s resumable=%s',
                        self.active['id'], event['op'], event.get('d') is True if event['op'] == 9 else None)

    async def gateway_disconnected(self):
        active = self.active
        if not active or active['finishing']:
            return
        socket = getattr(getattr(self.bot, 'ws', None), 'socket', None)
        error = socket.exception() if socket is not None else None
        log.warning('MIRA_DIAGNOSTIC session=%s stage=gateway_disconnect close_code=%s error_type=%s errno=%s channel_id=%s',
                    active['id'], getattr(socket, 'close_code', None), type(error).__name__ if error else None,
                    getattr(error, 'errno', None), active['voice_channel'].id)
        if not active['listening']:
            await self.interrupt('gateway_disconnected')
            return
        if 'gateway_reconnect_task' not in active:
            active['gateway_disconnected_at'] = asyncio.get_running_loop().time()
            active['gateway_reconnect_task'] = asyncio.create_task(self.wait_for_gateway(active))

    async def wait_for_gateway(self, active):
        await asyncio.sleep(GATEWAY_RECONNECT_SECONDS)
        if self.active is active and not active['finishing']:
            active.pop('gateway_reconnect_task')
            active.pop('gateway_disconnected_at')
            log.warning('MIRA_DIAGNOSTIC session=%s stage=gateway_reconnect outcome=timeout elapsed_seconds=%s',
                        active['id'], GATEWAY_RECONNECT_SECONDS)
            await self.interrupt('gateway_reconnect_timeout')

    async def gateway_reconnected(self, event):
        active = self.active
        if not active or active['finishing'] or not self.bot.ws or not self.bot.ws.open:
            return
        task = active.pop('gateway_reconnect_task', None)
        if task is None:
            return
        task.cancel()
        elapsed = asyncio.get_running_loop().time() - active.pop('gateway_disconnected_at')
        guild = self.bot.get_guild(int(active['actor']['guild_id']))
        member = guild.me if guild else None
        channel = getattr(getattr(member, 'voice', None), 'channel', None)
        capture = active['capture']
        audio_running = bool(capture.process and capture.process.returncode is None
                             and not capture.failed and not capture.closing and not capture.stopped.done())
        same_channel = getattr(channel, 'id', None) == active['voice_channel'].id
        log.info('MIRA_DIAGNOSTIC session=%s stage=gateway_reconnect event=%s elapsed_seconds=%.3f same_channel=%s audio_running=%s',
                 active['id'], event, elapsed, same_channel, audio_running)
        if not same_channel or not audio_running:
            await self.interrupt('gateway_reconnect_capture_unavailable')

    async def send_voice_gateway(self,payload):
        # A resumed Discord session replaces bot.ws. Never retain a bound
        # method from the socket that existed when the meeting started.
        async with asyncio.timeout(12):
            while True:
                socket=self.bot.ws
                try:
                    if socket is None or not socket.open:
                        await asyncio.sleep(0.5)
                        continue
                    await socket.send_as_json(payload)
                    return
                except (OSError, discord.ConnectionClosed):
                    await asyncio.sleep(0.5)

    async def gateway(self,event):
        if self.active and self.active.get('capture'):
            try:await self.active['capture'].gateway(event)
            except Exception:await self.interrupt('gateway_failed')

    async def leave_voice(self,guild_id):
        if not guild_id:return False
        try:
            await asyncio.wait_for(self.bot.ws.send_as_json({'op':4,'d':{
                'guild_id':str(guild_id),'channel_id':None,'self_mute':True,'self_deaf':False}}),3)
            return True
        except Exception:
            log.warning('Recorder voice leave deferred to reconnect')
            return False

    async def update_notice(self,active,text):
        notice=active.get('notice')
        if notice:
            with suppress(Exception):
                await notice.edit(content=text,view=None,allowed_mentions=discord.AllowedMentions.none())

    async def cleanup_idle_voice(self):
        async with self.lock:
            if self.active:return
            guild_id=settings.DISCORD_GUILD_ID
            guild=self.bot.get_guild(int(guild_id)) if guild_id and guild_id.isdigit() else None
            channel=getattr(getattr(getattr(guild,'me',None),'voice',None),'channel',None)
            recorder=getattr(self.bot,'voice_recorder','primary')
            configured=getattr(settings, VOICE_CHANNEL_SETTINGS[recorder])
            if not channel or str(channel.id)!=configured:return
            # Another live capture must never be disconnected by an idle worker.
            row=(await self.panel.state()).get('meeting') or {}
            if row.get('status') in ('STARTING','LISTENING','FINALIZING'):return
            await self.leave_voice(guild_id)

    async def close(self):
        if self.active:await self.interrupt('shutdown')
        if self.background:
            try:await asyncio.wait_for(asyncio.gather(*list(self.background),return_exceptions=True),5)
            except asyncio.TimeoutError:pass
        if self.active and self.active.get('capture'):await self.active['capture'].close()


def register_meeting_commands(bot,guild,*,name='takimi',label='Mira'):
    if not settings.DISCORD_MEETING_NOTES_ENABLED:return
    group=app_commands.Group(name=name,description=f'{label} dëgjon takimin dhe merr shënime')
    invite = 'Fto Mira-n të dëgjojë pa folur' if label == 'Mira' else f'Fto {label} të dëgjojë pa folur'
    @group.command(name='fillo',description=invite)
    async def start(interaction:discord.Interaction,titulli:str|None=None,departamenti:str|None=None):
        await interaction.response.defer(thinking=True)
        try:
            department=str(uuid.UUID(departamenti)) if departamenti else None
            await bot.meeting_capture.start(interaction,titulli,department)
        except Exception as exc:await interaction.followup.send(bot.error_message(exc),ephemeral=True)
    @group.command(name='mbaro',description='Ndalo dëgjimin dhe përgatit shënimet')
    async def stop(interaction:discord.Interaction):
        await interaction.response.defer(thinking=True)
        try:await bot.meeting_capture.stop(interaction)
        except Exception as exc:await interaction.followup.send(bot.error_message(exc),ephemeral=True)
    bot.tree.add_command(group,guild=guild)


async def handle_meeting_interaction(bot,interaction):
    _,_,action,sid=interaction.data['custom_id'].split(':');uuid.UUID(sid)
    from discord_meeting_control import acknowledge_button, in_control, require_control
    shared=in_control(interaction)
    if not await acknowledge_button(interaction, recorder=getattr(bot, 'voice_recorder', 'primary'),
                                    action=action, ephemeral=not shared):
        return
    if shared:require_control(interaction)
    else:await bot.private_channel(interaction.guild_id,interaction.channel_id,interaction.user.id)
    if action=='stop':await bot.meeting_capture.stop(interaction,sid);return
    if action not in ('view','save'):raise ValueError('Veprim i panjohur.')
    row=await bot.bridge(PREFIX+f'/{sid}/'+('save' if action=='save' else 'detail'),identity(interaction))
    parts=result_message(row)
    try:await interaction.followup.send('U ruajt.' if action=='save' else None,**parts,ephemeral=not shared)
    finally:
        if 'file' in parts:parts['file'].close()


async def deliver_meeting_results(bot):
    recorder=getattr(bot,'voice_recorder','primary')
    jobs=(await bot.bridge(PREFIX+'/delivery/claim',{'recorder':recorder}))['jobs']
    for job in jobs:
        if job.get('recorder')!=recorder:
            log.warning('Skipped meeting delivery from another recorder')
            continue
        try:
            if (not job.get('private_only') and job['guild_id']==settings.DISCORD_GUILD_ID
                    and job['channel_id']==settings.DISCORD_MEETING_CONTROL_CHANNEL_ID):
                channel=await bot.meeting_capture.panel.channel()
            else:
                channel=await bot.private_channel(job['guild_id'],job['channel_id'],job['discord_user_id'])
            row = await bot.bridge(PREFIX + f"/{job['id']}/detail", {
                'discord_user_id': job['discord_user_id'], 'guild_id': job['guild_id'],
                'channel_id': job.get('detail_channel_id', job['channel_id']),
            })
            ids=await send_durable(bot,channel,row)
            await bot.bridge(PREFIX+f"/{job['id']}/delivery/ack",{'delivery_token':job['delivery_token'],'message_ids':ids})
        except Exception:
            # Leave the lease unacknowledged; next claim retries without public fallback.
            continue
    if recorder == 'primary' and settings.MIRA_BZ_AUTOMATIC_ENABLED:
        await deliver_bz_followups(bot)


async def deliver_bz_followups(bot):
    jobs = (await bot.bridge(PREFIX + '/bz-delivery/claim', {}))['jobs']
    for job in jobs:
        try:
            channel = await bot.private_channel(job['guild_id'], job['channel_id'], job['discord_user_id'])
            sent = set()
            async for message in channel.history(limit=None, after=datetime.fromisoformat(job['since'])):
                if message.author.id == bot.user.id:
                    for embed in message.embeds:
                        footer = embed.footer.text or ''
                        if footer.startswith('Mira BZ '):
                            sent.update(footer.split()[2:])
            remaining = [item for item in job['items'] if item['marker'] not in sent]
            base = settings.FRONTEND_URL.rstrip('/')
            for start in range(0, len(remaining), 10):
                batch = remaining[start:start + 10]
                lines = [f"[{discord.utils.escape_markdown(item['title'] or 'Detyra')}]({base}/tasks/{item['task']})"
                         for item in batch]
                embed = discord.Embed(title="Mira · Ndryshime për BZ në 1H",
                    description="Hap detyrat dhe përgatitu për barazim në 1H-në e ardhshme.\n\n" + "\n".join(lines))
                embed.set_footer(text="Mira BZ " + " ".join(item['marker'] for item in batch))
                await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            await bot.bridge(PREFIX + f"/bz-delivery/{job['claim']}/ack", {})
        except Exception as exc:
            log.warning("Mira BZ Discord delivery error=%s", type(exc).__name__)
