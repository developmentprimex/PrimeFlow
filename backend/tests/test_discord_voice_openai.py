import io
import json
import os
import wave
import unittest
from unittest.mock import AsyncMock, patch
os.environ.setdefault('DATABASE_URL','postgresql+asyncpg://test:test@127.0.0.1/primeflow_test')
os.environ.setdefault('JWT_SECRET','voice-tests-not-a-production-secret')
from app.services import discord_voice_openai as provider
from app.config import settings

def wav(pcm=b'\x20\x10\x20\x10'*480):
    f=io.BytesIO()
    with wave.open(f,'wb') as w:w.setnchannels(2);w.setsampwidth(2);w.setframerate(48000);w.writeframes(pcm)
    return f.getvalue()

class VoiceProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(settings, 'SONIOX_API_KEY', None))

    async def test_quick_summary_has_five_sections_and_keeps_empty_decisions(self):
        from datetime import datetime, timezone
        quick = dict.fromkeys(provider.QUICK_SECTIONS, [])
        quick['discussion'] = ['GA dhe Ana diskutuan Modeco dhe Dantese.']
        quick['actions'] = ['GA kërkoi të kontrollohej Modeco deri nesër (20.11.2026).']
        quick['open_points'] = ['Për Dantese mungon përgjigjja e klientit.']
        response = {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(quick)}]}]}
        with patch.object(provider, 'with_retries', AsyncMock(return_value=response)) as call:
            result = await provider.summarize_meeting('Takimi', [{'speaker': 'GA', 'text': 'Kontrollojeni Modeco deri nesër.'},
                {'speaker': 'Ana', 'text': 'Pritet ende klienti për Dantese.'}],
                meeting_date=datetime(2026, 11, 19, 12, tzinfo=timezone.utc), quick=True)
        self.assertEqual(result, quick)
        payload = call.call_args.kwargs['json']
        self.assertTrue(payload['text']['format']['strict'])
        self.assertEqual(json.loads(payload['input'][1]['content'])['meeting_date'], '2026-11-19')

    def test_quick_summary_rejects_invalid_sections(self):
        with self.assertRaisesRegex(ValueError, 'invalid_quick_summary'):
            provider.checked_quick_summary('{"discussion": []}')
        quick = dict.fromkeys(provider.QUICK_SECTIONS, [])
        quick['discussion'] = ['Temë'] * 8
        with self.assertRaisesRegex(ValueError, 'quick_summary_too_long'):
            provider.checked_quick_summary(json.dumps(quick))

    async def test_normal_quick_summary_retries_when_combined_sections_exceed_250_words(self):
        quick = dict.fromkeys(provider.QUICK_SECTIONS, [])
        quick['discussion'] = [' '.join(['Temë'] * 140)]
        quick['actions'] = [' '.join(['Veprim'] * 116)]
        shortened = {**quick, 'discussion': [' '.join(['Temë'] * 104)]}

        def response(data):
            return {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': json.dumps(data)}]}]}

        with self.assertRaisesRegex(ValueError, 'quick_summary_word_limit'):
            provider.checked_quick_summary(json.dumps(quick))
        self.assertEqual(provider.checked_quick_summary(json.dumps(quick), max_words=275), quick)
        with patch.object(provider, 'with_retries', AsyncMock(side_effect=[response(quick), response(shortened)])) as call:
            result = await provider.summarize_meeting('Takim', [{'text': 'U diskutuan temat.'}], quick=True)
        self.assertEqual(result, shortened)
        self.assertEqual(call.await_count, 2)
        payload = call.await_args.kwargs['json']
        self.assertIn('Rishkruaje më shkurt', payload['input'][0]['content'])
        self.assertEqual(json.loads(payload['input'][1]['content'])['max_words'], 250)

    async def test_long_quick_summary_reduces_all_parts_before_final_output(self):
        quick = dict.fromkeys(provider.QUICK_SECTIONS, [])
        quick['decisions'] = ['Vendimi i pjesës së fundit.']

        def response(text):
            return {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': text}]}]}

        segments = [{'text': 'a' * 150, 'speaker': 'GA'}, {'text': 'b' * 150, 'speaker': 'Ana'}]
        with patch.object(provider, 'SUMMARY_DIRECT_CHARS', 250), patch.object(provider, 'SUMMARY_GROUP_CHARS', 200), \
             patch.object(provider, 'with_retries', AsyncMock(side_effect=[response('Pjesa e parë.'),
                 response('Vendimi i pjesës së fundit.'), response(json.dumps(quick))])) as call:
            self.assertEqual(await provider.summarize_meeting('Takimi', segments, quick=True), quick)
        final_payload = call.call_args.kwargs['json']
        self.assertEqual(json.loads(final_payload['input'][1]['content'])['segments'],
            ['Pjesa e parë.', 'Vendimi i pjesës së fundit.'])

    def test_discord_quick_summary_links_full_notes_and_warns_about_partial_transcript(self):
        from discord_voice_ui import result_message
        quick = dict.fromkeys(provider.QUICK_SECTIONS, [])
        quick['decisions'] = ['Vendimi i konfirmuar.']
        result = result_message({'id': 'test-id', 'title': 'Modeco', 'status': 'READY',
            'partial': True, 'started_at': '2026-11-19T09:00:00+00:00', 'quick_summary': quick,
            'draft_text': 'Ky është transkripti i plotë.'})
        embed = result['embed']
        self.assertEqual(embed.title, 'MIRA | Meeting Notes')
        for label in provider.QUICK_SECTIONS.values():
            self.assertIn(label, embed.description)
        self.assertIn('Regjistrimi ose transkripti është i pjesshëm.', embed.description)
        self.assertIn('/mira?tab=takimet&meeting=test-id&source=discord&view=full', embed.description)
        self.assertIn('/mira?tab=takimet&meeting=test-id&source=discord&view=transcript', embed.description)
        self.assertNotIn('Ky është transkripti i plotë', embed.description)

    async def test_short_speech_tail_is_padded_to_provider_minimum_without_changing_samples(self):
        pcm=b'\x20\x10\x20\x10'*960
        with patch.object(provider,'request',AsyncMock(return_value={'text':'Po.'})) as call:
            self.assertEqual(await provider.transcribe_segment(wav(pcm)),'Po.')
        audio=call.call_args.kwargs['files']['file'][1]
        with wave.open(io.BytesIO(audio),'rb') as w:
            self.assertGreaterEqual(w.getnframes(),4800)
            self.assertEqual(w.readframes(960),pcm)

    def openai(self,*responses):
        """Route provider HTTP calls to canned responses; returns the list of seen requests."""
        import httpx
        seen=[];queue=list(responses);real=httpx.AsyncClient
        def handler(request):
            seen.append(request);status,headers,body=queue.pop(0)
            return httpx.Response(status,headers=headers,json=body)
        transport=httpx.MockTransport(handler)
        return seen,patch.object(provider.httpx,'AsyncClient',lambda **kw:real(transport=transport,**kw))

    async def test_rate_limited_transcription_waits_and_retries_the_same_segment(self):
        seen,client=self.openai((429,{'retry-after':'3'},{'error':{}}),(503,{},{'error':{}}),(200,{},{'text':'Po.'}))
        with patch.object(settings,'MIRA_NOTES_OPENAI_API_KEY','test'),client,patch.object(provider.asyncio,'sleep',AsyncMock()) as sleep:
            self.assertEqual(await provider.transcribe_segment(wav()),'Po.')
        self.assertEqual(len(seen),3)
        self.assertEqual([c.args[0] for c in sleep.await_args_list],[3.0,4])

    async def test_rejected_transcription_is_not_retried_and_keeps_the_http_status(self):
        seen,client=self.openai((400,{},{'error':{}}))
        with patch.object(settings,'MIRA_NOTES_OPENAI_API_KEY','test'),client,patch.object(provider.asyncio,'sleep',AsyncMock()):
            with self.assertRaises(provider.ProviderError) as caught:await provider.transcribe_segment(wav())
        self.assertEqual(len(seen),1);self.assertEqual(caught.exception.status,400)
        # Other callers match on this message, so it must not change.
        self.assertEqual(str(caught.exception),'meeting_provider_failed');self.assertIsInstance(caught.exception,ValueError)

    async def test_persistent_rate_limit_gives_up_within_the_bot_upload_timeout(self):
        seen,client=self.openai(*[(429,{'retry-after':'120'},{'error':{}})]*5)
        with patch.object(settings,'MIRA_NOTES_OPENAI_API_KEY','test'),client,patch.object(provider.asyncio,'sleep',AsyncMock()) as sleep:
            with self.assertRaises(provider.ProviderError) as caught:await provider.transcribe_segment(wav())
        self.assertEqual(caught.exception.status,429);self.assertEqual(len(seen),3)
        self.assertLessEqual(sum(c.args[0] for c in sleep.await_args_list)+3*provider.TRANSCRIBE_TIMEOUT,90)

    async def test_silence_is_empty_and_invalid_wav_never_calls_provider(self):
        with patch.object(provider,'request',AsyncMock()) as call:
            self.assertEqual(await provider.transcribe_segment(wav(bytes(1920))), '')
            with self.assertRaises(ValueError):await provider.transcribe_segment(b'not audio')
            call.assert_not_awaited()

    async def test_albanian_model_prompt_and_transcript(self):
        with patch.object(provider,'request',AsyncMock(return_value={'text':'Kontrollo raportin.'})) as call:
            self.assertEqual(await provider.transcribe_segment(wav()),'Kontrollo raportin.')
            data=call.call_args.kwargs['data'];self.assertEqual(data['model'],'gpt-transcribe')
            self.assertIn('shqip',data['prompt']);self.assertNotIn('language',data)

    async def test_soniox_transcribes_discord_audio_and_falls_back_once_on_failure(self):
        soniox = AsyncMock(side_effect=[{'text': 'Po, e kryjmë.'}, ValueError('meeting_provider_failed')])
        openai = AsyncMock(return_value={'text': 'E kryjmë sot.'})
        audio = wav(b'\x20\x10\x20\x10' * 4800)
        with patch.object(settings, 'SONIOX_API_KEY', 'soniox-test'), \
                patch.object(provider.soniox_transcription, 'transcribe', soniox), \
                patch.object(provider, 'request', openai):
            self.assertEqual(await provider.transcribe_segment(audio), 'Po, e kryjmë.')
            openai.assert_not_awaited()
            self.assertEqual(await provider.transcribe_segment(audio), 'E kryjmë sot.')
        self.assertEqual(soniox.await_args.args, (audio,))
        self.assertEqual(soniox.await_args.kwargs['language_hint'], 'sq')
        self.assertNotIn('context', soniox.await_args.kwargs)
        self.assertEqual(openai.await_count, 1)
        self.assertLess(provider.SONIOX_SEGMENT_TIMEOUT + provider.TRANSCRIBE_TIMEOUT + 10, 90)

    async def test_summary_is_text_only_and_retains_speaker_references(self):
        response={'output':[{'type':'message','content':[{'type':'output_text','text':'Vendimet\nKontrollo.'}]}]}
        with patch.object(provider,'request',AsyncMock(return_value=response)) as call:
            result=await provider.summarize_meeting('Staff',[{'sequence':0,'speaker_id':'12','speaker_name':'Ana','start_ms':0,'end_ms':1000,'transcript':'Kontrollo.'}])
            # Notes carry no partial-audio banner, and the model is not told to write one.
            self.assertNotIn('PJESSHME',result);self.assertNotIn('partial',call.call_args.kwargs['json']['input'][1]['content'])
            payload=call.call_args.kwargs['json'];self.assertNotIn('tools',payload);self.assertFalse(payload['store'])
            self.assertIn('Ana',payload['input'][1]['content']);self.assertIn('Mos shpik',payload['input'][0]['content'])

    async def test_final_notes_follow_the_ga_meeting_structure_with_albanian_date(self):
        from datetime import datetime, timezone
        response={'output':[{'type':'message','content':[{'type':'output_text','text':'Përmbledhja:\nU rishikua plani.'}]}]}
        with patch.object(provider,'request',AsyncMock(return_value=response)) as call:
            result=await provider.summarize_meeting('Staff',[{'sequence':0,'speaker_name':'Ana','transcript':'Ana dërgon raportin të premten.'}],
                meeting_date=datetime(2026,6,26,8,0,tzinfo=timezone.utc))
        system=call.call_args.kwargs['json']['input'][0]['content']
        for heading in ('Përmbledhja:','Kapitujt & Temat:','Detyrat e Takimit:','Pyetjet Kryesore:','Shënime:'):
            self.assertIn(heading,system)
        self.assertIn('E pazgjidhur',system)
        # Short meetings get short notes: empty sections are dropped, nothing is repeated.
        self.assertIn('hiq të tjerat fare',system);self.assertIn('mos e përsërit',system)
        self.assertNotIn('Nuk u identifikuan detyra.',system)
        self.assertIn('[segmenti 0, Emri i folësit, 00:02–00:07]',system)
        self.assertTrue(result.startswith('E premte, 26 qershor 2026\nStaff\n\nPërmbledhja:'))

    async def test_default_title_with_channel_and_time_is_kept_without_a_second_date(self):
        from datetime import datetime, timezone
        response={'output':[{'type':'message','content':[{'type':'output_text','text':'**Përmbledhja:** Takimi nis.'}]}]}
        title='1H 820/10/11/1150/1420/16 · 20.10.2026 10:32'
        with patch.object(provider,'request',AsyncMock(return_value=response)):
            result=await provider.summarize_meeting(title,[{'sequence':0,'transcript':'Përshëndetje.'}],
                meeting_date=datetime(2026,10,20,8,32,tzinfo=timezone.utc))
        self.assertTrue(result.startswith(title+'\n\n**Përmbledhja:**'))

    async def test_brief_recorder_summary_does_not_rewrite_the_transcript(self):
        spoken = 'Po, po… e kam, e kam dërgu.'
        passages = [{'time': '00:00–00:02', 'speaker': 'Ana', 'text': spoken}]
        response = {'output': [{'type': 'message', 'content': [{'type': 'output_text',
            'text': 'Ana tha se e kishte dërguar.'}]}]}
        with patch.object(provider, 'request', AsyncMock(return_value=response)) as call:
            summary = await provider.summarize_meeting('1H', passages, brief=True, memory={'items': ['Oferta']})
        self.assertIn('2–4 fjali', call.call_args.kwargs['json']['input'][0]['content'])
        self.assertNotIn('Oferta', call.call_args.kwargs['json']['input'][1]['content'])
        notes = provider.transcript_notes('1H', passages, meeting_date=None, summary=summary, partial=True)
        self.assertIn('Regjistrimi është i pjesshëm.', notes)
        self.assertIn(f'\n\nAna: {spoken}', notes)
        self.assertNotIn('00:00–00:02', notes)
        self.assertTrue(notes.endswith('**Përmbledhje e shkurtër**\n\nAna tha se e kishte dërguar.'))

    async def test_partial_batches_keep_tasks_and_questions_and_only_the_last_pass_uses_the_template(self):
        systems=[]
        async def respond(path,**kwargs):
            systems.append(kwargs['json']['input'][0]['content'])
            return {'output':[{'type':'message','content':[{'type':'output_text','text':'Pjesë [0].'}]}]}
        with patch.object(provider,'request',respond):
            await provider.summarize_meeting('Staff',[{'sequence':i,'transcript':'x'*50000} for i in range(3)])
        self.assertGreater(len(systems),1)
        self.assertTrue(all('Detyrat e Takimit:' not in s and 'pyetjet' in s for s in systems[:-1]))
        self.assertIn('Detyrat e Takimit:',systems[-1])

    async def test_long_transcript_reduces_all_batches_including_last(self):
        seen=[]
        async def respond(path,**kwargs):
            seen.append(kwargs['json']['input'][1]['content'])
            return {'output':[{'type':'message','content':[{'type':'output_text','text':'Përmbledhje me burime [0,1,2].'}]}]}
        with patch.object(provider,'request',respond):
            await provider.summarize_meeting('Staff',[{'sequence':i,'transcript':('x'*50000 if i<2 else 'x'*30000+'LAST_DECISION')} for i in range(3)])
        self.assertGreater(len(seen),1);self.assertTrue(any('LAST_DECISION' in item for item in seen))

    async def test_a_20_minute_meeting_is_written_in_one_pass(self):
        # About 450 audio chunks of 50 characters: the compacted meeting needs no part summaries.
        chunks=[{'sequence':i,'speaker_id':str(10+i//20%3),'speaker_name':'Folës '+str(i//20%3),
            'start_ms':i*2600,'end_ms':i*2600+2500,'transcript':'y'*50} for i in range(450)]
        with patch.object(provider,'request',AsyncMock(return_value=text_response('**Përmbledhja:** x'))) as call:
            await provider.summarize_meeting('1H',provider.compact_transcript(chunks))
        self.assertEqual(call.await_count,1)

    async def test_final_notes_are_asked_to_be_complete_and_grow_with_the_meeting(self):
        with patch.object(provider,'request',AsyncMock(return_value=text_response('**Përmbledhja:** x'))) as call:
            await provider.summarize_meeting('1H',[{'segment':0,'speaker':'Ana','time':'00:00–00:05','text':'Po.'}])
        system=call.call_args.kwargs['json']['input'][0]['content']
        self.assertIn('Mos lër jashtë',system);self.assertIn('Gjatësia ndjek takimin',system)
        self.assertNotIn('të shkurtra',system);self.assertNotIn('një fjali për secilën',system)

    async def test_rate_limited_notes_wait_and_retry_with_a_long_timeout(self):
        seen,client=self.openai((429,{'retry-after':'7'},{'error':{}}),(200,{},text_response('**Përmbledhja:** x')))
        with patch.object(settings,'MIRA_NOTES_OPENAI_API_KEY','test'),client,patch.object(provider.asyncio,'sleep',AsyncMock()) as sleep:
            result=await provider.summarize_meeting('1H',[{'segment':0,'speaker':'Ana','time':'00:00–00:05','text':'Po.'}])
        self.assertTrue(result.endswith('**Përmbledhja:** x'));self.assertEqual(len(seen),2)
        self.assertEqual([c.args[0] for c in sleep.await_args_list],[7.0])
        self.assertGreaterEqual(provider.SUMMARY_TIMEOUT,180)

    async def test_rejected_notes_request_is_not_retried(self):
        seen,client=self.openai((400,{},{'error':{}}))
        with patch.object(settings,'MIRA_NOTES_OPENAI_API_KEY','test'),client,patch.object(provider.asyncio,'sleep',AsyncMock()):
            with self.assertRaises(provider.ProviderError) as caught:
                await provider.summarize_meeting('1H',[{'segment':0,'speaker':'Ana','time':'','text':'Po.'}])
        self.assertEqual(len(seen),1);self.assertFalse(caught.exception.transient)


class CompactTranscriptTests(unittest.TestCase):
    def chunk(self,sequence,speaker,start,end,text):
        return {'sequence':sequence,'speaker_id':speaker,'speaker_name':'Ana' if speaker=='1' else 'Besa',
            'start_ms':start,'end_ms':end,'transcript':text}

    def test_one_speakers_chunks_become_a_passage_until_someone_else_speaks(self):
        result=provider.compact_transcript([self.chunk(0,'1',0,10000,'Oferta'),self.chunk(1,'1',10000,14000,'del sot.'),
            self.chunk(2,'2',15000,17000,'Mirë.'),self.chunk(3,'1',18000,20000,'Faleminderit.')])
        self.assertEqual(result,[
            {'segment':0,'speaker':'Ana','time':'00:00–00:14','text':'Oferta del sot.'},
            {'segment':2,'speaker':'Besa','time':'00:15–00:17','text':'Mirë.'},
            {'segment':3,'speaker':'Ana','time':'00:18–00:20','text':'Faleminderit.'}])

    def test_a_long_pause_or_a_long_passage_starts_a_new_one(self):
        paused=provider.compact_transcript([self.chunk(0,'1',0,1000,'Po.'),self.chunk(1,'1',7000,8000,'Tjetra.')])
        self.assertEqual([p['segment'] for p in paused],[0,1])
        long=provider.compact_transcript([self.chunk(i,'1',i*1000,i*1000+1000,'z'*1000) for i in range(4)])
        self.assertEqual([p['segment'] for p in long],[0,2])
        self.assertTrue(all(len(p['text'])<provider.PASSAGE_MAX_CHARS for p in long))
        self.assertEqual(provider.compact_transcript([self.chunk(0,'1',3725000,3726000,'x')])[0]['time'],'62:05–62:06')


MEMORY={'items':[{'id':'a1','title':'Oferta Albaniaplast','description':'Arta e përgatit.','kind':'TASK','status':'OPEN',
    'people':['Arta'],'human_edited':False,'quiet':False,'version':1,
    'mentions':[{'date':'20.10 14:18','meeting':'1H','text':'Arta: deri të enjten.'}]}],'wrong_titles':['Printeri i ri'],'omitted':0}

def text_response(text):
    return {'output':[{'type':'message','content':[{'type':'output_text','text':text}]}]}

class MemoryProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_summary_payload_unchanged_without_memory(self):
        with patch.object(provider,'request',AsyncMock(return_value=text_response('**Përmbledhja:** x'))) as call:
            await provider.summarize_meeting('Staff',[{'sequence':0,'transcript':'Po.'}])
        payload=call.call_args.kwargs['json']
        self.assertEqual(payload['input'][0]['content'],provider.FINAL_SYSTEM)
        self.assertEqual(set(json.loads(payload['input'][1]['content'])),{'title','segments'})

    async def test_summary_final_call_receives_memory_and_rules(self):
        calls=[]
        async def respond(path,**kwargs):
            calls.append(kwargs['json']);return text_response('Pjesë [0].')
        with patch.object(provider,'request',respond):
            await provider.summarize_meeting('Staff',[{'sequence':i,'transcript':'x'*50000} for i in range(3)],memory=MEMORY)
        final,parts=calls[-1],calls[:-1]
        self.assertTrue(final['input'][0]['content'].endswith(provider.MEMORY_NOTES_RULES))
        sent=json.loads(final['input'][1]['content'])['kujtesa']
        self.assertEqual(sent['items'][0]['title'],'Oferta Albaniaplast');self.assertNotIn('wrong_titles',sent);self.assertNotIn('omitted',sent)
        self.assertTrue(parts and all('kujtesa' not in json.loads(p['input'][1]['content']) for p in parts))

    async def test_extract_memory_uses_strict_schema_and_returns_operations(self):
        operations=[{'action':'mention','item_id':'a1','title':None,'description':None,'kind':None,'people':['Arta'],
            'said':'Arta pret çmimet.','segments':[0]}]
        with patch.object(provider,'request',AsyncMock(return_value=text_response(json.dumps({'operations':operations})))) as call:
            result=await provider.extract_memory_operations('1H',[{'sequence':0,'speaker_name':'Arta','transcript':'Pres çmimet.'}],
                meeting_date=None,memory=MEMORY)
        self.assertEqual(result,operations)
        payload=call.call_args.kwargs['json']
        self.assertEqual(payload['text']['format']['type'],'json_schema');self.assertIs(payload['text']['format']['strict'],True)
        self.assertIs(payload['store'],False);self.assertEqual(payload['model'],settings.DISCORD_AI_MODEL)
        self.assertNotIn('tools',payload)
        self.assertIn('Mos shpik',payload['input'][0]['content'])
        self.assertIn(provider.MEMORY_DATA_RULE,payload['input'][0]['content'])
        content=json.loads(payload['input'][1]['content'])
        self.assertEqual(content['kujtesa']['wrong_titles'],['Printeri i ri'])

    async def test_extract_memory_long_transcript_uses_part_step(self):
        calls=[]
        async def respond(path,**kwargs):
            calls.append(kwargs['json'])
            return text_response(json.dumps({'operations':[]}) if 'text' in kwargs['json'] else 'Detaje [0, Ana].')
        with patch.object(provider,'request',respond):
            result=await provider.extract_memory_operations('1H',[{'sequence':i,'transcript':'x'*12000} for i in range(3)],
                meeting_date=None,memory=MEMORY)
        self.assertEqual(result,[])
        self.assertGreaterEqual(len([c for c in calls if 'text' not in c]),2)
        self.assertEqual(len([c for c in calls if 'text' in c]),1);self.assertIn('text',calls[-1])

    async def test_extract_memory_invalid_json_raises(self):
        with patch.object(provider,'request',AsyncMock(return_value=text_response('jo json'))):
            with self.assertRaisesRegex(ValueError,'invalid_memory_response'):
                await provider.extract_memory_operations('1H',[{'sequence':0,'transcript':'Po.'}],meeting_date=None,memory=MEMORY)
