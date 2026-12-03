"""Few-step Discord controls for M3 and tomorrow, backed by durable questions."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import discord
import discord_ui as task_ui
from app.services.discord_m3 import KINDS, SLOTS, context_key
from app.services.daily_realization_explanation import reason_requires_comment
from app.services.discord_task_status import PAUSED_TASK_MESSAGE
from app.services.daily_rlz_compliance import REASON_LABELS
from app.services.primeflow_report import report_timezone
from datetime import datetime
from discord_m2_client import actor
from discord_interactions import prepare_modal, open_modal
from discord_m2_approvals import parse_date

log = logging.getLogger(__name__)


def date_default(value):
    return datetime.fromisoformat(value).astimezone(report_timezone()).strftime('%d.%m.%Y') if value else ''


def form_date(value, current):
    # Preserve the complete instant when an autofilled field is left untouched.
    return current if current and value.strip() == date_default(current) else parse_date(value, current)


def prompt(job, page=0):
    if job.get('retired'):
        return job['resolved']
    row, kind = job['snapshot'], job['kind']
    if job.get('paused'):
        title = discord.utils.escape_markdown(row['title'][:500])
        return f'**M3 · Detyrë në pauzë**\n**{title}**\n\n{PAUSED_TASK_MESSAGE}'
    if kind == 'tomorrow_task':
        title = discord.utils.escape_markdown(task_ui.heading(row))
        text = f"**[{title}](<{task_ui.task_url(job['task_id'])}>)**"
        if job.get('postponement'):
            state = job['postponement']
            text += ' · ' + ('⏳ ' if state['status'] == 'PENDING' else '') + state['status_label']
        elif job.get('resolved'):
            text += ' · ✅ ' + job['resolved'][:80]
        elif job.get('answered'):
            label = {'PO': 'Po', 'JO': 'Jo', 'postpone': 'U shty'}.get(job.get('answer', {}).get('action'), '')
            text += ' · ✅ ' + label
        if job.get('comment'):
            text += ' · 💬'
        if pause_label := row.get('pause_label'):
            text += '\n' + discord.utils.escape_mentions(discord.utils.escape_markdown(pause_label))
        return text
    text = f"<@{job['discord_user_id']}> **{'M3' if kind in {'untouched', 'delivery', 'meeting', 'realization'} else 'NESËR'} · {KINDS[kind]}**\n"
    if kind == 'tomorrow':
        text += f"**{job['target_date']} · {len(row['tasks'])} detyra**\n"
        text += 'Po për të gjitha plotëson vetëm detyrat ende pa përgjigje. Përgjigjet dhe komentet individuale ruhen.'
    else:
        text += '**' + discord.utils.escape_markdown(row['title'][:500]) + '**\n'
        if kind == 'untouched':
            text += 'Detyra është TODO. Pse nuk ka progres sot? Komento, shëno progresin, mbylle ose shtyje.'
            text += '\nZgjidh arsyen. Komenti është opsional për PV dhe Planifikim javor.'
        elif kind == 'delivery':
            text += 'A është dorëzuar për M3? Zgjidh Po ose Jo dhe shto komentin.'
        elif kind == 'realization':
            text += (f"Më {datetime.fromisoformat(job['day']):%d.%m.%Y}, realizimi në kontrollin e orës 16:15 "
                     f"ishte **{row['percent']:g}%**. Pse ishte nën 50%?")
        elif kind == 'meeting':
            if row.get('time'):
                text += 'Ora: ' + datetime.fromisoformat(row['time']).astimezone(report_timezone()).strftime('%H:%M') + '\n'
            text += 'A është mbajtur takimi apo është anuluar?'
        elif kind == 'tomorrow_task':
            if row.get('due_tomorrow'):
                text += '\n⏰ **Due nesër**\n'
            if row.get('deadline_important'):
                text += '🔴 **Deadline Important**\n'
            text += '\n'
            text += f"Start: {row.get('start_date') or '—'} · Due: {row.get('due_date') or '—'}\n"
            text += 'A kryhet nesër?' if row.get('due_tomorrow') else 'A punohet nesër?'
            text += '\nNëse jo, komento ose shtyje menjëherë.'
        elif kind == 'slot':
            text += f"Data: {job['target_date']} · Sloti yt: **{row.get('slot') or 'PA SLOT'}**\n"
            for peer in row.get('peers', []):
                text += f"{peer['people']}: **{peer['slot'] or 'PA SLOT'}**\n"
            text += 'Vendos slotin.' if row.get('missing_slot') else 'A e konfirmon slotin tënd, apo e ndryshon sipas kolegut?'
    if job.get('postponement'):
        state = job['postponement']
        text += '\n\n' + ('⏳ ' if state['status'] == 'PENDING' else '') + '**' + state['status_label'] + '**'
        if job.get('comment'):
            text += '\n' + discord.utils.escape_markdown(job['comment'][:250])
    elif job.get('resolved'):
        text += '\n\n✅ ' + job['resolved']
    elif job.get('plan_changed'):
        text += '\n\n⚠️ Plani ka ndryshuar pas përgjigjes. Kontrolloje dhe konfirmoje përsëri.'
    elif job.get('answered'):
        answer = job.get('answer', {})
        label = {'PO': 'Po', 'JO': 'Jo', 'done': 'U mbyll', 'progress': 'Në progres',
                 'postpone': 'U shty', 'comment': 'U komentua', 'held': 'Mbajtur', 'canceled': 'Anuluar',
                 'slot': answer.get('slot', '')}.get(answer.get('action'), '')
        text += '\n\n✅ **PËRGJIGJA: ' + label + '**'
        if job.get('comment'):
            text += '\n' + discord.utils.escape_markdown(job['comment'][:250])
    elif job.get('comment'):
        text += '\n\n💬 ' + discord.utils.escape_markdown(job['comment'][:250])
    return text[:1950]


def controls(job, page=0):
    view = discord.ui.View(timeout=None)
    if job.get('retired'):
        return view
    kind, qid, row = job['kind'], job['id'], job['snapshot']

    def button(label, action, style=discord.ButtonStyle.secondary, row=0):
        view.add_item(discord.ui.Button(label=label, custom_id=f'pf:m3:{action}:{qid}', style=style, row=row))

    if job.get('postponement', {}).get('status') == 'PENDING':
        if job.get('task_id'):
            button('Hap detyrën', 'open')
        view.add_item(discord.ui.Button(label='Raporti M3', custom_id='pf:reports:m3:0', row=4))
        return view
    if not job.get('resolved'):
        if kind == 'untouched':
            for label, action in [('Shëno arsyen', 'comment'), ('Në progres', 'progress'), ('Mbylle', 'done'), ('Shtyje', 'postpone')]:
                button(label, action)
        elif kind == 'tomorrow':
            button('Po për të gjitha', 'PO', discord.ButtonStyle.success)
        elif kind == 'tomorrow_task':
            button('Po, kryhet' if row.get('due_tomorrow') else 'Po, punohet', 'PO', discord.ButtonStyle.success)
            button('Jo — shtyje', 'postpone')
            if job.get('task_id'):
                button('Hap detyrën', 'open')
            button('Koment', 'comment')
        elif kind == 'delivery':
            button('Po, e dorëzova', 'PO', discord.ButtonStyle.success)
            button('Jo — komento', 'JO')
            if job.get('answer', {}).get('action') == 'PO':
                button('Ndrysho / shto koment', 'yescomment')
        elif kind == 'meeting':
            button('Po, u mbajt', 'held', discord.ButtonStyle.success)
            button('Jo, u anulua', 'canceled')
        elif kind == 'realization':
            button('Shkruaj komentin' if not job.get('answered') else 'Ndrysho komentin', 'comment')
        elif kind == 'slot':
            slot = row.get('slot')
            if slot in SLOTS:
                button(f'Konfirmoj {slot}', f'slot:{slot}', discord.ButtonStyle.success)
            peer_slots = sorted({p['slot'] for p in row.get('peers', []) if p.get('slot') in SLOTS} - {slot})
            for alternate in peer_slots[:4]:
                button(f'Si kolegu: {alternate}', f'slot:{alternate}')
            view.add_item(discord.ui.Select(placeholder='Vendos / ndrysho slotin', custom_id=f'pf:m3:pickslot:{qid}', row=1,
                options=[discord.SelectOption(label=value, value=value) for value in SLOTS]))
    if job.get('task_id') and (kind != 'tomorrow_task' or job.get('resolved')):
        button('Hap detyrën', 'open', row=2 if kind == 'slot' else 0)
    view.add_item(discord.ui.Button(label='Raporti M3', custom_id='pf:reports:m3:0', row=4))
    return view


def card_origin(message):
    origin = task_ui.report_card_origin(message)
    return origin[1] if origin and origin[0] == 'm3' else None


def with_return(view, message=None, *, question_id=None):
    return task_ui.report_return(view, message, report_kind='m3', question_id=question_id)


def report_content(job, message):
    return task_ui.report_card_content(job, message, report_kind='m3', prompt=prompt)


async def show_detail(bot, interaction, job, detail, page=0, *, notice=None):
    await task_ui.show_report_card(bot, interaction, job, detail, page, report_kind='m3', prompt=prompt, notice=notice)


async def save(bot, interaction, job, action, comment='', *, source_message=None, **fields):
    result = await bot.bridge(f"/bot/m3/{job['id']}/answer", {**actor(interaction), 'action': action, 'comment': comment,
        'expected_answered_at': job.get('answered_at'), 'plan_key': job.get('plan_key'),
        'request_id': str(interaction.id), **fields})
    if result.get('slot_reminder'):
        message = source_message or getattr(interaction, 'message', None)

        async def proceed(click, slot):
            latest = await save(bot, click, job, action, comment, source_message=message,
                                **{**fields, 'slot': slot, 'continue_with_16': slot == '16:00'})
            if latest is None:
                return 'Zgjedhja kërkon konfirmim.'

        await confirm_16_view(interaction, result['slot_reminder'], proceed)
        return
    if detail := result.get('reporting_choice'):
        message = source_message or getattr(interaction, 'message', None)

        async def save_reason(click, reason):
            confirmations = {**fields.get('reporting_choice_confirmations', {}),
                             detail['confirmation_field']: {'key': detail['key'], 'reason': reason}}
            await save(bot, click, job, action, comment, source_message=message,
                       **{**fields, 'reporting_choice_confirmations': confirmations})

        async def use_peer_slot(click, slot):
            confirmations = dict(fields.get('reporting_choice_confirmations', {}))
            confirmations.pop(detail['confirmation_field'], None)
            await save(bot, click, job, action, comment, source_message=message,
                       **{**fields, 'slot': slot, 'continue_with_16': False,
                          'reporting_choice_confirmations': confirmations})

        await bot.show_reporting_choice(interaction, result, on_reason=save_reason, on_slot=use_peer_slot)
        return
    latest = await bot.bridge(f"/bot/m3/{job['id']}/open", actor(interaction))
    message = source_message or getattr(interaction, 'message', None)
    if message:
        await message.edit(content=prompt(latest), embeds=[], view=controls(latest), suppress=True, allowed_mentions=discord.AllowedMentions.none())
    else:
        original = await interaction.edit_original_response(content=prompt(latest), view=controls(latest), embeds=[], allowed_mentions=discord.AllowedMentions.none())
        await original.edit(suppress=True)
    for child in result.get('updates', []):
        try:
            channel = await bot.private_channel(child['guild_id'], child['channel_id'], child['discord_user_id'])
            related = await channel.fetch_message(int(child['message_id']))
            await related.edit(content=prompt(child), embeds=[], view=controls(child), suppress=True, allowed_mentions=discord.AllowedMentions.none())
        except Exception as exc:
            log.warning('Tomorrow confirmation refresh %s failed: %s', child['id'], type(exc).__name__)
    return latest


async def confirm_16_view(source, message, proceed, *, channel=None):
    user_id = source.author.id if channel is not None else source.user.id
    view = discord.ui.View(timeout=180)
    accept = discord.ui.Button(label='Vazhdo me 16:00', style=discord.ButtonStyle.primary)
    change = discord.ui.Button(label='Ndërro slotin', style=discord.ButtonStyle.secondary)
    alternatives = discord.ui.Select(
        placeholder='Zgjidh slotin e ri',
        options=[discord.SelectOption(label=slot, value=slot) for slot in SLOTS if slot != '16:00'],
    )

    async def save_choice(click, slot):
        if click.user.id != user_id:
            return
        view.stop()
        if channel is None:
            await click.response.edit_message(content=f'Po ruhet sloti {slot}…', view=None)
        else:
            await click.response.defer(ephemeral=True, thinking=True)
            await click.message.edit(view=None)
        try:
            notice = await proceed(click, slot)
        except Exception as exc:
            await click.edit_original_response(content=click.client.error_message(exc), view=None)
        else:
            await click.edit_original_response(content=notice or f'Sloti {slot} u ruajt.', view=None)

    async def choose_other(click):
        if click.user.id != user_id:
            return
        if alternatives not in view.children:
            view.add_item(alternatives)
        await click.response.edit_message(view=view)

    async def keep_slot(click):
        await save_choice(click, '16:00')

    async def choose_slot(click):
        await save_choice(click, alternatives.values[0])

    accept.callback = keep_slot
    change.callback = choose_other
    alternatives.callback = choose_slot
    view.add_item(accept)
    view.add_item(change)
    if channel is None:
        await source.followup.send(message, view=view, ephemeral=True)
    else:
        await channel.send(message, view=view)


class AnswerModal(discord.ui.Modal):
    def __init__(self, bot, job, action, source_message=None, *, reason_code=None):
        super().__init__(title=('M3 · ' + job['snapshot']['title'])[:45], timeout=900)
        self.bot, self.job, self.action, self.source_message = bot, job, action, source_message
        self.reason_code = reason_code
        self.dates = {}
        if action == 'postpone':
            for field, label in (('start_date', 'Start'), ('due_date', 'Due')):
                item = discord.ui.TextInput(label=label, default=date_default(job['live_dates'].get(field)),
                    placeholder='DD.MM.YYYY', required=True, max_length=32)
                self.dates[field] = item
                self.add_item(item)
        if action == 'progress':
            self.progress = discord.ui.TextInput(label='Progresi % (1–99)', default=str(max(1, min(job.get('progress', 1), 99))), max_length=2)
            self.add_item(self.progress)
        self.comment = None
        if not reason_requires_comment(reason_code):
            return
        optional = action in {'PO', 'held'}
        label = 'Komenti' if reason_code else 'Komenti (opsional)' if optional else 'Komenti / arsyeja'
        self.comment = discord.ui.TextInput(label=label,
            style=discord.TextStyle.paragraph, required=not optional, max_length=4000,
            default=job.get('comment') or None)
        self.add_item(self.comment)

    async def on_submit(self, interaction):
        await interaction.response.defer()
        try:
            fields = {}
            if self.reason_code is not None:
                fields['reason_code'] = self.reason_code
            if self.action == 'postpone':
                fields.update({field: form_date(str(item), self.job['live_dates'].get(field)) for field, item in self.dates.items()})
                fields['expected_dates'] = self.job['live_dates']
            if self.action == 'progress':
                fields['progress'] = int(str(self.progress))
            comment = str(self.comment) if self.comment is not None else self.job.get('comment') or ''
            await save(self.bot, interaction, self.job, self.action, comment, source_message=self.source_message, **fields)
        except Exception as exc:
            await interaction.followup.send(self.bot.error_message(exc), ephemeral=True)


async def choose_untouched_reason(bot, interaction, job, action, *, deferred):
    source_message = interaction.message
    selected = job.get('daily_reason_code', job.get('answer', {}).get('reason_code'))
    view = discord.ui.View(timeout=180)
    reasons = discord.ui.Select(placeholder='Zgjidh arsyen', options=[
        discord.SelectOption(label=label, value=code, default=code == selected)
        for code, label in REASON_LABELS.items()
    ])

    async def select_reason(click):
        if click.user.id != interaction.user.id:
            await click.response.send_message('Kjo zgjedhje i përket personit që hapi pyetjen.', ephemeral=True)
            return
        reason = reasons.values[0]
        if reason_requires_comment(reason) or action in {'progress', 'postpone'}:
            latest, deferred = await prepare_modal(click, lambda: bot.bridge(f"/bot/m3/{job['id']}/open", actor(click)))
            if latest.get('resolved'):
                update_picker = click.edit_original_response if deferred else click.response.edit_message
                await update_picker(content=latest['resolved'], view=None)
                return
            await open_modal(click, AnswerModal(bot, job, action, source_message, reason_code=reason), deferred=deferred)
            return
        await click.response.defer()
        try:
            await save(bot, click, job, action, job.get('comment') or '', source_message=source_message, reason_code=reason)
            await click.edit_original_response(content='U ruajt në PrimeFlow.', view=None)
        except Exception as exc:
            await click.followup.send(bot.error_message(exc), ephemeral=True)

    reasons.callback = select_reason
    view.add_item(reasons)
    if deferred:
        await interaction.edit_original_response(content='Zgjidh arsyen.', view=view)
    else:
        await interaction.response.send_message('Zgjidh arsyen.', view=view, ephemeral=True)


async def handle(bot, interaction):
    _, _, action, qid, *extra = interaction.data['custom_id'].split(':')
    # Slots include colons in their value; the question id is last in those IDs.
    if action in {'slot', 'page'}:
        qid, extra = extra[-1], [':'.join([qid, *extra[:-1]])]
    async def load():
        await bot.private_channel(interaction.guild_id, interaction.channel_id, interaction.user.id)
        return await bot.bridge(f'/bot/m3/{qid}/open', actor(interaction))

    deferred = False
    acknowledged = action in {'PO', 'open', 'detail', 'return', 'page', 'task', 'slot', 'pickslot', 'held', 'question'}
    if acknowledged:
        if action == 'task':
            await interaction.response.defer(ephemeral=True, thinking=True)
        else:
            await interaction.response.defer()
        job = await load()
    else:
        job, deferred = await prepare_modal(interaction, load)
    # Older task cards used a separate No button. It now opens the same date
    # form, so existing messages follow the combined flow as well.
    if job['kind'] == 'tomorrow_task' and action == 'JO':
        action = 'postpone'
    if action == 'question':
        await interaction.edit_original_response(content=prompt(job), embeds=[], view=controls(job),
            allowed_mentions=discord.AllowedMentions.none())
        return
    if action in {'open', 'detail'} and job.get('task_id'):
        detail = await bot.current_detail(interaction, job['task_id'])
        await show_detail(bot, interaction, job, detail, int(extra[0]) if action == 'detail' else 0)
        return
    if action == 'return':
        await interaction.message.edit(content=report_content(job, interaction.message),
            embeds=[], view=controls(job), suppress=True, allowed_mentions=discord.AllowedMentions.none())
        return
    if job.get('resolved'):
        if acknowledged or deferred:
            await interaction.message.edit(content=prompt(job), view=controls(job), suppress=True)
            if deferred or action == 'task':
                await interaction.edit_original_response(content='Gjendja u rifreskua.', view=None)
        else:
            await interaction.response.edit_message(content=prompt(job), view=controls(job), suppress_embeds=True)
        return
    if action == 'page':
        await interaction.message.edit(content=prompt(job, int(extra[0])), view=controls(job, int(extra[0])), suppress=True)
    elif action == 'task':
        task_id = interaction.data['values'][0]
        selected = await bot.bridge(f'/bot/m3/{qid}/tasks/{task_id}', actor(interaction))
        message = await interaction.edit_original_response(content=prompt(selected), view=controls(selected))
        await message.edit(suppress=True)
    elif action in {'slot', 'pickslot'}:
        slot = extra[0] if action == 'slot' else interaction.data['values'][0]
        await save(bot, interaction, job, 'slot', slot=slot, expected_slot_key=context_key('slot', job['snapshot']))
    elif action == 'held':
        await save(bot, interaction, job, 'held')
    elif action == 'PO' and job['kind'] in {'tomorrow', 'tomorrow_task'}:
        await save(bot, interaction, job, 'PO', job.get('comment', ''))
    elif action == 'PO':
        await save(bot, interaction, job, 'PO', job.get('comment', '') if job.get('answer', {}).get('action') == 'PO' else '')
    elif job['kind'] == 'untouched':
        await choose_untouched_reason(bot, interaction, job, action, deferred=deferred)
    else:
        await open_modal(interaction, AnswerModal(bot, job, 'PO' if action == 'yescomment' else action,
            getattr(interaction, 'message', None)), deferred=deferred)


async def deliver(bot):
    jobs = (await bot.bridge('/bot/m3/claim', {}))['jobs']
    semaphore = asyncio.Semaphore(3)

    async def send(job):
        async with semaphore:
            try:
                previous_test_message_id = job.get('previous_test_message_id')
                channel = await bot.private_channel(job['guild_id'], job['channel_id'], job['discord_user_id'])
                job = await bot.bridge(f"/bot/m3/{job['id']}/open", {key: job[key] for key in ('discord_user_id', 'guild_id', 'channel_id')})
                if job.get('answered') or job.get('resolved'):
                    return
                nonce = hashlib.sha256(f"m3:{job['id']}".encode()).hexdigest()[:24]
                message = await bot.http.request(discord.http.Route('POST', '/channels/{channel_id}/messages', channel_id=channel.id),
                    json={'content': prompt(job), 'components': controls(job).to_components(), 'flags': 4,
                        'allowed_mentions': {'parse': [], 'users': [job['discord_user_id']]}, 'nonce': nonce, 'enforce_nonce': True})
                await bot.bridge(f"/bot/m3/{job['id']}/ack", {key: job[key] for key in ('discord_user_id', 'guild_id', 'channel_id')} | {'message_id': str(message['id'])})
                if previous_test_message_id and previous_test_message_id != str(message['id']):
                    try:
                        previous = await channel.fetch_message(int(previous_test_message_id))
                        await previous.edit(content='Prova M3 u mbyll. Raportimi i rregullt u dërgua më poshtë.',
                            embeds=[], view=None, allowed_mentions=discord.AllowedMentions.none())
                    except (discord.HTTPException, ValueError):
                        log.warning('Could not retire the earlier M3 trial message')
            except Exception as exc:
                log.warning('M3 delivery %s failed: %s', job['id'], type(exc).__name__)
    # Preserve task order and send the final confirmation after task cards.
    for job in jobs:
        await send(job)
