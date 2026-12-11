"""Discord controls for M2; every reply is bound to a durable question ID."""
from __future__ import annotations

import hashlib
import asyncio
import logging
from datetime import date, datetime, time

import discord
import discord_ui as task_ui
from discord_interactions import prepare_modal, open_modal
from app.services.discord_m2 import DUE_DATE_ONLY_MESSAGE, KINDS, MOVEMENTS
from app.services.daily_realization_explanation import reason_requires_comment
from app.services.discord_task_status import PAUSED_TASK_MESSAGE
from app.services.primeflow_report import report_timezone


def actor(interaction):
    return {'discord_user_id': str(interaction.user.id), 'guild_id': str(interaction.guild_id),
            'channel_id': str(interaction.channel_id)}


def prompt(job):
    row = job['snapshot']
    if job.get('paused'):
        title = discord.utils.escape_markdown(row['title'][:500])
        return f'**M2 · Detyrë në pauzë**\n**{title}**\n\n{PAUSED_TASK_MESSAGE}'
    pause_label = row.get('pause_label')
    pause_line = '\n' + discord.utils.escape_mentions(discord.utils.escape_markdown(pause_label)) if pause_label else ''
    if job.get('platform_status') and not job.get('task_actionable'):
        choice = ''
        if job.get('platform_answered') and job.get('choice'):
            choice = ('Vazhdon në PM: ' if job['kind'] == 'continuation' else 'Dorëzuar: ') + job['choice'] + '\n'
        return f"**M2 · {KINDS[job['kind']]}**\n**{row['title']}**{pause_line}\n\n{choice}✅ {job['platform_status']}"[:1900]
    if job['kind'] in {'delivery', 'continuation'}:
        pm = job['kind'] == 'continuation'
        text = f"<@{job['discord_user_id']}> **M2 · {'PM' if pm else 'Dorëzimi'}**\n**{row['title']}**{pause_line}"
        if pm and job.get('postponement', {}).get('status') == 'APPROVED':
            return text + '\n\n✅ **Shtyrja u konfirmua nga Diellza.**'
        if job.get('answered'):
            text += ('\n\n✅ **Vazhdon në PM**' if pm else '\n\n✅ **E dorëzuar**') if job.get('choice') == 'PO' else ('\n\n⏸ **Nuk vazhdon në PM**' if pm else '\n\n⏳ **Ende pa dorëzuar**')
            if pm and job.get('choice') == 'JO':
                reason = next((item['label'] for item in job['reasons'] if item['value'] == job.get('reason_code')), None)
                if reason:
                    text += f'\nArsyeja: {reason}'
        else:
            text += '\n\nA vazhdon në PM?' if pm else '\n\nA e ke dorëzuar detyrën?'
        if job.get('postponement'):
            from app.services.discord_m2_postponements import STATUS_LABELS
            text += '\n' + STATUS_LABELS[job['postponement']['status']]
        return text[:1900]
    text = f"<@{job['discord_user_id']}> **M2 · {KINDS[job['kind']]}**\n{row['title']}{pause_line}"
    if job.get('platform_status') == DUE_DATE_ONLY_MESSAGE:
        return f"{text}\n\n{DUE_DATE_ONLY_MESSAGE}"[:1900]
    if job['kind'] == 'unfinished':
        status = job.get('task_status', row.get('status'))
        if row.get('priority_follow_up') and status == 'TODO':
            text += '\n\n**Pse nuk ke vazhduar me këtë detyrë?** Te Koment, zgjidh arsyen dhe shkruaj komentin.'
        elif row.get('priority_follow_up') and status == 'IN_PROGRESS':
            text += '\n\n**A ke vazhduar sot me këtë detyrë?** Nëse jo, shëno pse te Koment.'
            if job.get('choice') == 'PO':
                text += '\n✅ **Ka vazhduar**'
        elif not job.get('my_view_pm_choice'):
            text += '\n\nA vazhdon me këtë detyrë në PM?'
        if row.get('due_label') == 'SOT':
            text += '\n**Pse nuk është kryer?** Sot është afati.'
            if row.get('priority_follow_up'):
                text += ' Zgjidh arsyen dhe plotëso komentin.'
        related = job.get('continuation', {})
        pm_choice = job.get('my_view_pm_choice') or (related.get('choice') if related.get('answered') else None)
        if pm_choice:
            text += '\n✅ **Vazhdon në PM**' if pm_choice == 'PO' else '\n⏸ **Nuk vazhdon në PM**'
        if job.get('postponement'):
            from app.services.discord_m2_postponements import STATUS_LABELS
            text += '\n' + STATUS_LABELS[job['postponement']['status']]
        return text[:1900]
    if job['kind'] == 'postponed':
        text += f"\n**{MOVEMENTS.get(row.get('postponement_kind'), 'Shtyrje')}**"
        for field, label in (('start', 'Start'), ('due', 'Due')):
            if row.get(f'old_{field}_date') != row.get(f'{field}_date'):
                text += f"\n{label}: {row.get(f'old_{field}_date') or '—'} → {row.get(f'{field}_date') or '—'}"
        text += '\nZgjidh arsyen dhe shpjego pse u shty.'
    elif job['kind'] == 'progress':
        text += f"\nStatusi: {row.get('status', '—')} · Progresi: {row.get('progress', 0)}%\nShëno progresin, arsyen dhe çfarë ka mbetur."
    else:
        text += '\nPse nuk është kryer? Shëno arsyen dhe komentin.'
    if job.get('answered'):
        value = job.get('choice') or next((reason['label'] for reason in job['reasons'] if reason['value'] == job.get('reason_code')), '')
        text += f"\n\n**PËRGJIGJA e fundit: {value}**"
    return text[:1900]


def controls(job):
    view = discord.ui.View(timeout=None)
    def finish():
        blocked = job.get('platform_status') in {'Detyra nuk është më aktive në PrimeFlow.',
            'Përgjegjësit e detyrës ndryshuan në PrimeFlow.', DUE_DATE_ONLY_MESSAGE, PAUSED_TASK_MESSAGE}
        if not blocked:
            view.add_item(discord.ui.Button(label='Koment', custom_id=f"pf:m2:note:{job['id']}"))
        return view
    open_task = discord.ui.Button(label='Hap detyrën', custom_id=f"pf:m2:open:{job['id']}")
    if job.get('platform_status') and not job.get('task_actionable'):
        if job['kind'] == 'unfinished' and job['platform_status'] == 'Detyra u përfundua në PrimeFlow.':
            view.add_item(discord.ui.Button(label='Mbyllur', style=discord.ButtonStyle.success,
                custom_id=f"pf:m2:done:{job['id']}", disabled=True, row=0))
            open_task.row = 0
            view.add_item(open_task)
            return finish()
        view.add_item(open_task)
        return finish()
    if job['kind'] == 'unfinished':
        open_task.label = 'Hape'
        view.add_item(open_task)
        view.add_item(discord.ui.Button(label='Mbylle', style=discord.ButtonStyle.success,
            custom_id=f"pf:m2:done:{job['id']}"))
        pending = job.get('postponement', {}).get('status') == 'PENDING'
        view.add_item(discord.ui.Button(label='Në pritje të konfirmimit' if pending else 'Shtyje',
            custom_id=f"pf:m2a:request:{job['id']}", disabled=pending))
        row = job['snapshot']
        if not job.get('my_view_pm_choice') and (
            not row.get('priority_follow_up') or (row.get('due_label') == 'SOT' and row.get('am_pm') in {'AM', 'AM/PM'})
        ):
            view.add_item(discord.ui.Button(label='Vazhdon në PM', style=discord.ButtonStyle.primary,
                custom_id=f"pf:m2:continue:{job['id']}", disabled=job.get('continuation', {}).get('choice') == 'PO'))
            view.add_item(discord.ui.Button(label='Nuk vazhdon në PM', custom_id=f"pf:m2:declinepm:{job['id']}"))
        if row.get('priority_follow_up') and job.get('task_status', row.get('status')) == 'IN_PROGRESS':
            view.add_item(discord.ui.Button(label='Po, ka vazhduar', style=discord.ButtonStyle.success,
                custom_id=f"pf:m2:worked:{job['id']}", disabled=job.get('choice') == 'PO'))
        if row.get('priority_follow_up') and row.get('due_label') == 'SOT' and job.get('reasons'):
            view.add_item(reason_select(job))
        return finish()
    if job['kind'] == 'continuation' and job.get('postponement', {}).get('status') == 'APPROVED':
        view.add_item(open_task)
        return finish()
    if job['kind'] in {'delivery', 'continuation'}:
        view.add_item(discord.ui.Button(label='Po, vazhdon' if job['kind'] == 'continuation' else 'Po, e dorëzova', style=discord.ButtonStyle.success,
            custom_id=f"pf:m2:reply:{job['id']}:PO"))
        view.add_item(discord.ui.Button(label='Jo — shëno pse', style=discord.ButtonStyle.secondary,
            custom_id=f"pf:m2:reply:{job['id']}:JO"))
        if job['kind'] == 'continuation':
            pending = job.get('postponement', {}).get('status') == 'PENDING'
            view.add_item(discord.ui.Button(label='Në pritje të konfirmimit' if pending else 'Kërko shtyrje',
                style=discord.ButtonStyle.secondary, custom_id=f"pf:m2a:request:{job['id']}", disabled=pending))
            if not (pending or job.get('answered') or job.get('my_view_pm_choice')):
                view.add_item(discord.ui.Button(label='Po për të gjitha', style=discord.ButtonStyle.success,
                    custom_id=f"pf:m2:continueall:{job['id']}", row=1))
    else:
        view.add_item(reason_select(job))
    view.add_item(open_task)
    return finish()


def reason_select(job):
    return discord.ui.Select(placeholder='Zgjidh arsyen dhe shto komentin',
        custom_id=f"pf:m2:reason:{job['id']}",
        options=[discord.SelectOption(label=reason['label'][:100], value=reason['value']) for reason in job['reasons']])


def report_content(job, message):
    return task_ui.report_card_content(job, message, report_kind='m2', prompt=prompt)


async def show_detail(bot, interaction, job, detail, page=0, *, notice=None):
    await task_ui.show_report_card(bot, interaction, job, detail, page, report_kind='m2', prompt=prompt, notice=notice)


async def save_reply(bot, interaction, job, *, reason=None, comment='', choice=None, source_message=None):
    """Save and update the original question; only failures create a notice."""
    await bot.private_channel(interaction.guild_id, interaction.channel_id, interaction.user.id)
    await bot.bridge(f"/bot/m2/{job['id']}/answer", {**actor(interaction),
        'reason_code': reason, 'comment': comment, 'choice': choice,
        'expected_answered_at': job.get('answered_at')})
    latest = None
    try:
        latest = await bot.bridge(f"/bot/m2/{job['id']}/open", actor(interaction))
        message = source_message or getattr(interaction, 'message', None)
        if message:
            await message.edit(content=report_content(latest, message), embeds=[], view=controls(latest),
                suppress=True, allowed_mentions=discord.AllowedMentions.none())
        else:
            await interaction.edit_original_response(content=prompt(latest), embeds=[], view=controls(latest), allowed_mentions=discord.AllowedMentions.none())
    except Exception:
        import logging
        logging.getLogger(__name__).warning('M2 answer saved, message refresh failed: %s', job['id'])
        await interaction.followup.send('U ruajt në PrimeFlow, por pyetja nuk u rifreskua. Provo përsëri.', ephemeral=True)
    return latest


async def save_all_pm(bot, interaction, question_id):
    await interaction.response.defer()
    channel = await bot.private_channel(interaction.guild_id, interaction.channel_id, interaction.user.id)
    result = await bot.bridge(f'/bot/m2/{question_id}/continue-all', actor(interaction))
    updates = {job['id']: job for job in result['updates']}
    if not updates:
        await interaction.followup.send('Nuk ka pyetje PM në pritje për t’u konfirmuar.', ephemeral=True)
        return

    async def refresh(message, job):
        try:
            await message.edit(content=report_content(job, message), embeds=[], view=controls(job),
                suppress=True, allowed_mentions=discord.AllowedMentions.none())
        except discord.NotFound:
            return True
        except discord.HTTPException:
            logging.getLogger(__name__).warning('M2 confirmation refresh failed: %s', message.id)
            return False
        return True

    current = interaction.message
    refreshed = await refresh(current, updates[question_id]) if question_id in updates else True
    buttons = {f'pf:m2:reply:{qid}:PO': job for qid, job in updates.items()}
    # Personal /m2 reports can show additional copies without a stored message ID.
    day_start = datetime.combine(date.fromisoformat(result['day']), time.min, report_timezone())
    try:
        async for message in channel.history(after=day_start, limit=None):
            if message.id == current.id or message.author.id != bot.user.id:
                continue
            job = next((buttons[button.custom_id] for row in message.components for button in row.children
                        if getattr(button, 'custom_id', None) in buttons), None)
            if job:
                refreshed = await refresh(message, job) and refreshed
    except discord.HTTPException:
        logging.getLogger(__name__).warning('M2 confirmation could not read the personal channel')
        refreshed = False
    count = len(updates)
    notice = f'U shënua **Po** për vazhdimin në PM te **{count}** {"detyrë" if count == 1 else "detyra"}.'
    if not refreshed:
        notice += ' Disa karta mund të shfaqin ende gjendjen e mëparshme.'
    await interaction.followup.send(notice, ephemeral=True)


def add_am_reason_field(modal, job):
    selected = job.get('reason_code')
    field = discord.ui.Select(placeholder='Zgjidh arsyen', options=[
        discord.SelectOption(label=item['label'], value=item['value'], default=item['value'] == selected)
        for item in job['reasons']
    ])
    modal.add_item(discord.ui.Label(text='Arsyeja', component=field))
    return field


class CommentOnlyModal(discord.ui.Modal):
    def __init__(self, bot, job):
        unfinished = job['kind'] == 'unfinished'
        super().__init__(title='Arsyeja dhe komenti · M2' if unfinished else 'Shto koment · M2', timeout=900)
        self.bot, self.job = bot, job
        self.reason = add_am_reason_field(self, job) if unfinished else None
        self.comment = discord.ui.TextInput(label='Komenti', style=discord.TextStyle.paragraph,
            required=True, max_length=4000)
        self.add_item(discord.ui.Label(text='Komenti', component=self.comment) if unfinished else self.comment)

    async def on_submit(self, interaction):
        await interaction.response.defer()
        try:
            await self.bot.bridge(f"/bot/m2/{self.job['id']}/comment", {**actor(interaction),
                'comment': str(self.comment), 'request_id': str(interaction.id),
                **({'reason_code': self.reason.values[0]} if self.reason is not None else {})})
        except Exception as exc:
            await interaction.followup.send(self.bot.error_message(exc), ephemeral=True)


class ReplyModal(discord.ui.Modal):
    def __init__(self, bot, job, *, reason=None, choice=None, source_message=None):
        super().__init__(title='Komenti për PM' if job['kind'] == 'continuation' else 'Komenti për dorëzimin' if choice == 'PO' else 'PËRGJIGJA për M2', timeout=900)
        self.bot, self.job, self.reason, self.choice = bot, job, reason, choice
        self.source_message = source_message
        self.pm_reason = None
        if job['kind'] == 'continuation' and choice == 'JO':
            selected = job.get('reason_code') if job.get('choice') == 'JO' else None
            self.pm_reason = discord.ui.Select(options=[
                discord.SelectOption(label=item['label'], value=item['value'], default=item['value'] == selected)
                for item in job['reasons']
            ])
            self.add_item(discord.ui.Label(text='Arsyeja', component=self.pm_reason))
        comment_required = self.pm_reason is not None or (choice != 'PO' and reason_requires_comment(reason))
        self.comment = discord.ui.TextInput(label=('Pse nuk vazhdon në PM?' if job['kind'] == 'continuation' else 'Pse nuk u dorëzua?') if choice == 'JO' else 'Komenti / progresi' if comment_required else 'Komenti (opsional)',
            style=discord.TextStyle.paragraph, required=comment_required, max_length=4000,
            default=(job.get('comment') or None) if choice == job.get('choice') else None)
        self.add_item(discord.ui.Label(text='Komenti', component=self.comment) if self.pm_reason is not None else self.comment)

    async def on_submit(self, interaction):
        await interaction.response.defer()
        try:
            reason = self.pm_reason.values[0] if self.pm_reason is not None else self.reason
            await save_reply(self.bot, interaction, self.job, reason=reason, comment=str(self.comment),
                             choice=self.choice, source_message=self.source_message)
        except Exception as exc:
            await interaction.followup.send(self.bot.error_message(exc), ephemeral=True)


async def refresh_unfinished(bot, interaction, latest, message, *, notice=None):
    content = prompt(latest)
    if notice:
        content = content[:1500] + '\n\n⚠ ' + notice[:400]
    await message.edit(content=content, embeds=[], view=controls(latest),
        suppress=True, allowed_mentions=discord.AllowedMentions.none())
    related = latest.get('continuation', {})
    if related.get('message_id') and str(related['message_id']) != str(message.id):
        try:
            channel = await bot.private_channel(interaction.guild_id, interaction.channel_id, interaction.user.id)
            pm_message = await channel.fetch_message(int(related['message_id']))
            fresh = await bot.bridge(f"/bot/m2/{related['id']}/open", actor(interaction))
            await pm_message.edit(content=prompt(fresh), embeds=[], view=controls(fresh),
                suppress=True, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            import logging
            logging.getLogger(__name__).warning('M2 related card refresh deferred: %s', latest['id'])


class ContinuePMModal(discord.ui.Modal):
    def __init__(self, bot, job, source_message):
        super().__init__(title='Nuk vazhdon në PM', timeout=900)
        self.bot, self.job, self.source_message = bot, job, source_message
        previous = job.get('continuation') or {}
        self.reason = add_am_reason_field(self, {**job, 'reason_code': previous.get('reason_code')})
        self.comment = discord.ui.TextInput(label='Pse nuk vazhdon në PM?',
            default=previous.get('comment') if previous.get('choice') == 'JO' else None,
            style=discord.TextStyle.paragraph, required=True, max_length=4000)
        self.add_item(discord.ui.Label(text='Komenti', component=self.comment))

    async def on_submit(self, interaction):
        await interaction.response.defer()
        await save_am_pm_choice(self.bot, interaction, self.job, self.source_message, 'JO',
                                reason_code=self.reason.values[0], comment=str(self.comment))


async def save_am_pm_choice(bot, interaction, job, message, choice, **explanation):
    try:
        latest = await bot.bridge(f"/bot/m2/{job['id']}/continue-pm", {**actor(interaction),
            'choice': choice, 'request_id': str(interaction.id),
            'expected_answered_at': job.get('continuation', {}).get('answered_at'), **explanation})
    except Exception as exc:
        await interaction.followup.send(bot.error_message(exc), ephemeral=True)
        return
    try:
        await refresh_unfinished(bot, interaction, latest, message)
    except Exception:
        await interaction.followup.send('Përgjigjja për PM u ruajt në M2, por karta nuk u rifreskua.', ephemeral=True)


async def handle(bot, interaction):
    parts = interaction.data['custom_id'].split(':')
    if parts[2] == 'continueall':
        await save_all_pm(bot, interaction, parts[3])
        return
    direct_yes = parts[2] == 'reply' and parts[4] == 'PO'
    async def load():
        await bot.private_channel(interaction.guild_id, interaction.channel_id, interaction.user.id)
        return await bot.bridge(f'/bot/m2/{parts[3]}/open', actor(interaction))

    deferred = False
    if direct_yes or parts[2] in {'open', 'detail', 'return', 'question', 'done', 'worked', 'continue'}:
        await interaction.response.defer()
        job = await load()
    else:
        job, deferred = await prepare_modal(interaction, load)
    if job.get('paused') and parts[2] not in {'open', 'detail', 'return', 'question'}:
        if not interaction.response.is_done():
            await interaction.response.defer()
        await interaction.message.edit(content=report_content(job, interaction.message), embeds=[], view=controls(job),
            suppress=True, allowed_mentions=discord.AllowedMentions.none())
        if deferred:
            await interaction.edit_original_response(content=PAUSED_TASK_MESSAGE, view=None)
        return
    if parts[2] == 'note':
        await open_modal(interaction, CommentOnlyModal(bot, job), deferred=deferred)
        return
    if parts[2] == 'worked':
        await bot.bridge(f"/bot/m2/{job['id']}/comment", {**actor(interaction),
            'comment': 'Ka vazhduar.', 'continued': True, 'request_id': str(interaction.id)})
        latest = await bot.bridge(f"/bot/m2/{job['id']}/open", actor(interaction))
        await refresh_unfinished(bot, interaction, latest, interaction.message)
        return
    if parts[2] in {'done', 'continue', 'declinepm'}:
        if job['kind'] != 'unfinished':
            raise ValueError('Ky veprim vlen vetëm për detyrën AM të pambyllur.')
        if parts[2] == 'continue':
            await save_am_pm_choice(bot, interaction, job, interaction.message, 'PO')
            return
        if parts[2] == 'declinepm':
            await open_modal(interaction, ContinuePMModal(bot, job, interaction.message), deferred=deferred)
            return
        notice = None
        detail = await bot.current_detail(interaction, job['task_id'])
        result = await bot.apply(interaction, job['task_id'], detail['fingerprint'],
            [task_ui.action('update_task', {'status': 'DONE'})], 'M2: Mbylle detyrën AM.')
        latest = await bot.bridge(f"/bot/m2/{job['id']}/open", actor(interaction))
        if result['status'] != 'DONE':
            notice = result['message']
        await refresh_unfinished(bot, interaction, latest, interaction.message, notice=notice)
        return
    if parts[2] == 'question':
        await interaction.edit_original_response(content=prompt(job), embeds=[], view=controls(job),
            allowed_mentions=discord.AllowedMentions.none())
        return
    if parts[2] in {'open', 'detail'}:
        detail = await bot.current_detail(interaction, job['task_id'])
        await show_detail(bot, interaction, job, detail, int(parts[4]) if parts[2] == 'detail' else 0)
        return
    if parts[2] == 'return':
        await interaction.message.edit(content=report_content(job, interaction.message), embeds=[],
            view=controls(job), suppress=True, allowed_mentions=discord.AllowedMentions.none())
        return
    if direct_yes:
        await save_reply(bot, interaction, job, choice='PO',
            comment=(job.get('comment') or '') if job.get('choice') == 'PO' else '')
        return
    if parts[2] == 'comment' and job.get('choice') != 'PO':
        send = interaction.followup.send if deferred else interaction.response.send_message
        await send('PËRGJIGJA ka ndryshuar. Zgjidh Po ose Jo përsëri.', ephemeral=True)
        return
    reason = interaction.data['values'][0] if parts[2] == 'reason' else None
    choice = parts[4] if parts[2] == 'reply' else 'PO' if parts[2] == 'comment' else None
    await open_modal(interaction, ReplyModal(bot, job, reason=reason, choice=choice,
        source_message=getattr(interaction, 'message', None)), deferred=deferred)


async def deliver(bot):
    jobs = (await bot.bridge('/bot/m2/claim', {}))['jobs']
    semaphore = asyncio.Semaphore(3)
    async def send(job):
        async with semaphore:
            await send_one(bot, job)
    await asyncio.gather(*(send(job) for job in jobs))


async def send_one(bot, job):
    try:
        channel = await bot.private_channel(job['guild_id'], job['channel_id'], job['discord_user_id'])
        # Recheck the link and assignment immediately before delivery.
        job = await bot.bridge(f"/bot/m2/{job['id']}/open", {key: job[key] for key in ('discord_user_id', 'guild_id', 'channel_id')})
        if (job['answered'] or job.get('paused') or job.get('platform_status') == DUE_DATE_ONLY_MESSAGE
                or (job['kind'] == 'continuation' and job.get('my_view_pm_choice'))):
            return
        nonce = hashlib.sha256(f"m2:{job['id']}".encode()).hexdigest()[:24]
        message = await bot.http.request(discord.http.Route('POST', '/channels/{channel_id}/messages', channel_id=channel.id),
            json={'content': prompt(job), 'components': controls(job).to_components(),
                  'allowed_mentions': {'parse': [], 'users': [job['discord_user_id']]},
                  'nonce': nonce, 'enforce_nonce': True})
        await bot.bridge(f"/bot/m2/{job['id']}/ack", {key: job[key] for key in ('discord_user_id', 'guild_id', 'channel_id')} | {'message_id': str(message['id'])})
    except Exception as exc:
        # Do not log task text, replies, or credentials.
        import logging
        logging.getLogger(__name__).warning('M2 delivery %s failed: %s', job['id'], type(exc).__name__)
