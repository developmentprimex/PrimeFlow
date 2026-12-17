# Asistenti personal PrimeFlow në Discord

## Identiteti Mira Zhvillim

`python discord_ai_agent_bot.py` lidh regjistruesin e veçantë të kanalit zanor Zhvillim.
Konfiguro `DISCORD_AI_AGENT_BOT_TOKEN` dhe `DISCORD_AI_AGENT_VOICE_CHANNEL_ID`
në `.env`. Në server ruhen te `C:\PrimeFlowOps\MiraAIAgent\.env`, jashtë
checkout-it të publikimit (`DISCORD_AI_AGENT_ENV_FILE` e ndryshon këtë vend).
Token-i duhet të jetë i ndryshëm nga `DISCORD_BOT_TOKEN` dhe
`MIRA_HOST_BOT_TOKEN`. Publiko `DISCORD_AI_AGENT_BOT_USER_ID` dhe ID-në e kanalit
Zhvillim edhe te `.env` e API-së/botit kryesor, që të ruajnë lejet dhe ndarjen.

Hyr në kanalin zanor Zhvillim dhe nga kanali yt personal përdor
`/mira-zhvillim fillo`. `/mira-zhvillim mbaro` ndal dëgjimin dhe përgatit shënimet;
`/mira-zhvillim statusi` tregon nëse po dëgjon. Boti vetëm merr shënime, pa folur.
Hyn automatikisht nga e hëna në të premte në **08:04, 11:59 dhe 16:09**, sipas
`APP_TIMEZONE` (Europe/Budapest), edhe kur kanali është bosh. Orari i veçantë
`DISCORD_AI_AGENT_AUTO_JOIN_TIMES` mund të boshatiset për ta çaktivizuar;
`DISCORD_AI_AGENT_AUTO_OWNER_DISCORD_ID` përcakton organizatorin e lidhur në
PrimeFlow. Të dyja mund të vendosen edhe te `.env` private e Mira Zhvillim.
Kontrolli bëhet çdo 15 sekonda, me deri në tri tentativa lidhjeje brenda katër
minutave nga orari. Një regjistrim aktiv nuk ndërpritet nga orari automatik.
Nuk hyn vetëm pse procesi lidhet; hyn kur bie orari. Nëse askush nuk vjen,
del pas 10 minutash. Kur largohet personi i fundit,
ndalet pas 30 sekondash. Shënimet e takimeve të nisura nga orari ruhen
automatikisht në PX Notes, njësoj si 1H, dhe paneli Mira Zhvillim te `mira-kontrolli`
shfaq gjendjen **Ruajtur** me lidhjen te Mira → Shënimet. Nëse ruajtja dështon,
shënimet mbeten të gatshme për shikim/ruajtje manuale. Takimet e nisura me
`/mira-zhvillim fillo` ruajnë rrjedhën ekzistuese të shikimit dhe ruajtjes manuale.

Nëse regjistrimi përfundoi ose u ndërpre, **Mbaro** e verifikon sesionin në API dhe
heq lidhjen zanore të mbetur; shënimet e gatshme ruhen. Një buton i vjetër nuk
ndalon një takim të ri. Gjatë rilidhjes, boti pastron praninë zanore vetëm kur
nuk ka regjistrim aktiv. Njoftimi “Mira po dëgjon” përditësohet dhe butoni i tij
hiqet kur ndalet dëgjimi. Kërkesat e autorizuara të ndalimit zbatohen edhe nga
punëtori që e mban regjistrimin, gjatë rrahjes së radhës të lidhjes.

Migrimi `0174_discord_separate_recorders` lejon një takim aktiv për secilin
regjistrues (`primary` për 1H dhe `ai_agent` për Mira Zhvillim), me sesione,
token-a punëtori dhe segmente audio të veçanta. `/takimi` mbetet për regjistruesin
ekzistues; komandat `/mira` dhe Mira Host nuk ndryshohen.
`.discord-ai-agent-status.json` verifikon identitetin, serverin dhe lejet e kanalit.
Mira Host dhe regjistruesi ekzistues 1H vazhdojnë me proceset e tyre.

Kanalet personale përdorin emrin e personit të lidhur: `primeflow-rinesa`,
`primeflow-elsa`, etj. Nëse emri është zënë, shtohet mbiemri ose një prapashtesë.
Lidhja me llogarinë identifikohet nga ID-ja dhe topic-u i kanalit, pavarësisht emrit.

## Raportet me komandë

### M1: përgjigjet nga GA te kërkesat e stafit

Seksioni **A ka reply nga GA tek detyrat nga stafi për GA?** plotësohet
automatikisht nga kanali `#det-nga-stafi-per-ga`, ID `1572160944358953042`.
`DISCORD_GA_REPLIES_CHANNEL_ID` lejon ndryshimin e këtij burimi. Identiteti GA
merret vetëm nga lidhja aktive Discord e përdoruesit `gane.arifaj` në serverin
e konfiguruar, jo nga emri i afishuar në Discord.

Çdo mesazh fillestar nga një person tjetër që përmend GA dhe ka tekst ose
bashkëngjitje llogaritet si një kërkesë, edhe nëse përmban disa pyetje.
Një përmendje bosh, dokumentet pa përmendje, botët dhe mesazhet e sistemit nuk
numërohen. Përgjigjja konfirmohet vetëm nga një **Reply** i GA (edhe përmes
zinxhirit të përgjigjeve) ose mesazhi i tij në thread-in publik të kërkesës.
Mesazhet e lira, reagimet dhe përgjigjet e kolegëve nuk e mbyllin kërkesën.
Prandaj **pa reply të lidhur** nuk provon mungesën e një përgjigjeje jashtë
kësaj rrjedhe. Nuk bëhet lidhje automatike me taska të platformës sipas titullit.

Boti lexon 30 ditët e fundit çdo 120 sekonda, pa dërguar mesazhe ose ndryshuar
lejet e kanalit. Kufijtë janë 2000 mesazhe kryesore, 25 thread-e publike dhe deri
500 mesazhe për thread. Në databazë ruhet evidenca ditore me statusin e
leximit. M1 dhe M2 shfaqin një rresht për çdo përgjigje ose koment të GA. Për një Reply
shfaq edhe inicialet e autorit dhe fjalinë e parë të mesazhit origjinal, pa URL.
M1 përfshin mesazhet e GA nga 16:30 e ditës së kaluar dhe M2 nga 08:00 e
datës së raportit, deri në momentin e gjenerimit sipas orës së raportit.
Komentet e pavarura plotësojnë vetëm kolonën e përgjigjes.
Kur burimi konfirmon se s’ka Reply, tabela shfaq «Asnjë reply».
Kur burimi dështon ose është më i vjetër se 5 minuta, raporti shfaq se teksti
i përgjigjeve është i padisponueshëm.

Gjenerimi, rifreskimi dhe preview/dërgimi i M1 dhe M2 përdorin këtë përmbledhje;
emaili dhe bashkëngjitjet marrin të njëjtin seksion. Kur hapet një raport
në formatin e vjetër, teksti merret nga evidenca e datës së raportit për ID-të
e përgjigjeve të referuara. Pyetja për ndryshimin e planit, M1 PIKAT, M2 PIKAT dhe M3
mbeten me rrjedhat ekzistuese.

Aktivizimi kërkon migrimin `0190_discord_ga_reply_snapshot`, rinisjen e API-së
dhe botit kryesor, lidhjen aktive të GA dhe `DISCORD_MESSAGE_CONTENT_ENABLED=true`.
Boti duhet të ketë `View Channel` dhe `Read Message History` në kanalin burim.
Kodi nuk i ndryshon këto leje automatikisht. Verifiko numërimin në server përpara
se ta konsiderosh aktiv; testet lokale nuk kontaktojnë Discord-in.

Në kanalin personal të krijuar nga `/lidh`, `/m2` dhe `/m3` hapin raportin
personal të ditës, edhe jashtë orarit të njoftimeve automatike. Çdo pyetje vjen
drejtpërdrejt në mesazhin e vet, me të njëjtin tekst dhe butona si dërgimi
automatik M2/M3. Pyetjet shfaqen si mesazhe të pavarura, pa citim të përsëritur
të pyetjes së parë. Nuk kërkohet zgjedhja e detyrës nga një listë paraprake.
**Raporti M2/M3** hap listën ndihmëse, ku **Rifresko** merr gjendjen aktuale.
Përgjigjet ruhen në të njëjtat pyetje të ditës dhe
hapja manuale nuk konsumon njoftimin automatik. `/m3` sjell bashkë pyetjet M3
të orës 15:50 dhe planifikimin e nesërm të orës 16:10: detyrat, slotet dhe
konfirmimin përfundimtar të planit. Orari automatik vazhdon të funksionojë.

Kërkohet rinisja e API-ve dhe botit që regjistron komandat; nuk ka migrim të ri.

## Pyetjet M2 në 11:45

**Hap detyrën** shfaq kartën e plotë në të njëjtin mesazh M2: statusin, slotin,
afatin, të gjitha pikat, komentet dhe veprimet e detyrës. Teksti i gjatë shfletohet
me faqe pa mesazhe shtesë. **Kthehu te M2** rikthen pyetjen me përgjigjen aktuale.
Butoni mbetet i përdorshëm edhe kur PËRGJIGJA është plotësuar në PrimeFlow ose
shtyrja është konfirmuar.

### Përgjigjet e plotësuara në PrimeFlow

Punëtori kontrollon edhe jashtë orarit M2 nëse pyetjet e dërguara kanë marrë
përgjigje në platformë. Statusi Mbajtur/Anuluar i takimit, Po/Jo dhe komentet
e përgjigjeve M2, arsyet/komentet e realizimit dhe përfundimi i detyrës përditësojnë
mesazhin ekzistues Discord pa dërguar mesazh të ri. Butonat e përgjigjes hiqen
kur pyetja është plotësuar; komentet nuk publikohen në kanalin e kërkuesit.
Ndryshimi i statusit përditëson përsëri mesazhin, ndërsa pastrimi i një përgjigjeje
manuale M2 ose statusi takimi rikthen pyetjen. **Koment manual** i shtyrjeve
mbetet shënim i pavarur dhe nuk llogaritet si PËRGJIGJA e punonjësit.

Kërkohet `0168_discord_answer_sync`. Gjurmët e përditësimit dhe marrjes së
konfirmimit ruhen në databazë dhe riprovohen pas dështimit të përkohshëm të Discord-it.
Mesazhet që përdoruesi i ka fshirë nuk krijohen përsëri. Lidhjet e revokuara
ndalen dhe identiteti rishikohet para çdo përditësimi. Sinkronizimi bëhet
zakonisht brenda ciklit 30 sekonda, sipas radhës së mesazheve.

Takimet interne dhe externe të AM që kanë përfunduar dhe nuk kanë ende status
Mbajtur/Anuluar marrin pyetjen **M2 · A u mbajt takimi?** gjatë mbledhjes 11:45–12:00.
Pyetja shkon te personat e caktuar manualisht në takim me lidhje aktive Discord.
Kur takimi nuk ka persona të caktuar, i shkon Diellza Veliut (`diellza.veliu`).
Një person i caktuar pa Discord nuk e kthen takimin në rast pa përgjegjës.
Kjo pyetje nuk varet nga aktivizimi i kujtesës para takimit dhe nuk pyet për
takime ende në zhvillim. PËRGJIGJA ruan statusin e të njëjtës datë në Common View,
përditëson pyetjet e pjesëmarrësve dhe nuk mbishkruan një status tashmë të plotësuar.

Boti ekzistues kontrollon çdo 30 sekonda nga 11:45 deri para 12:00, të hënën–të
premten, sipas zonës kohore të raporteve. Në kanalin personal të secilit përdorues
të lidhur me `/lidh`, dërgon pyetje me përmendje për detyrat e caktuara atij:

- Detyrat AM/AM-PM të pakryera me Due Date sot, përfshirë 08:00 dhe Deadline,
  duke përdorur pikërisht përzgjedhjen e raportit M2.
  **Vazhdon në PM** hap formularin me koment të detyrueshëm për punën e pakryer
  në AM. Dërgimi ruan bashkë komentin te detyra AM në M2 PIKAT PËR RAPORTIM
  dhe PO/komentin te vazhdimi PM, përfshirë emailin/eksportet. Anulimi nuk ruan
  PO. Komenti personal shtohet një herë; datat, periudha dhe arsyeja RLZ ruhen.
  Te kartat që janë tashmë **M2 · PM**, **Po, vazhdon** ruhet direkt pa formular;
  komenti mbetet veprim më vete.
- Shtyrjet SOT/SOT ose Deadline dhe shtyrjet e sotme para pauzës. Pyetja dallon
  Start + Due, vetëm Start dhe vetëm Due, dhe tregon datat para/pas ndryshimit.
  Një shtyrje që ka tashmë arsyen dhe komentin për ndryshimin nuk pyetet përsëri.
  Nëse e njëjta shtyrje është në të dyja tabelat, dërgohet vetëm një pyetje.
- Progresi për detyrat e hapura AM/AM-PM me F, GA ose personale me GA.
- Dorëzimi për secilën detyrë M2 ose M2/3: PO/JO; JO kërkon koment.
  PO ruhet me një klikim; komenti mund të shtohet veçmas nga **Koment**.
  Ruajtja përditëson të njëjtën pyetje në Discord pa mesazhe të reja konfirmimi.
  Teksti i komentit ruhet në PrimeFlow dhe nuk afishohet poshtë pyetjes në Discord.

Për arsyet përdoret lista e njëjtë si te shtyrjet/My View në PrimeFlow. Zgjedhja
hap formularin e komentit; ruajtja bëhet me dërgimin e formularit. Komenti ruhet
si përgjigje M2 me autor, shtohet te komenti personal i detyrës pa fshirë tekstin
e mëparshëm, dhe arsyeja/komenti operacional ruhen te gjendja ditore e detyrës.
Për shtyrjet, PËRGJIGJA e Discord-it shfaqet vetëm te kolona **Komenti**;
**Koment manual** mbetet fushë e pavarur për shënimet nga faqja e raportit.
Dorëzimi ruhet në raport dhe te komenti i detyrës; PO nuk e mbyll detyrën.
Raporti përditëson kolonat e përgjigjeve dhe numëruesin SA/TOTALI. Për detyrat me
disa përgjegjës, secili përgjigjet veçmas: një JO e bën rezultatin JO; PO shfaqet
kur të gjithë marrësit e pyetjes janë përgjigjur PO.

Pyetjet/përgjigjet ruhen në `discord_m2_questions` dhe i mbijetojnë rinisjes.
Klikimi i përsëritur nuk shton dy komente.
PËRGJIGJA mund të ndryshohet gjatë së njëjtës ditë: p.sh. JO me koment, pastaj
PO kur dorëzohet. Raporti tregon përgjigjen e fundit; komentet e mëparshme dhe
auditimi mbeten si historik. Një formular i vjetër nuk mbishkruan një përgjigje
të ndryshuar ndërkohë. Revokimi i lidhjes, heqja e caktimit,
dita e kaluar ose një shtyrje e re refuzojnë përgjigjen e vjetër. Nuk kërkohet AI
ose Message Content Intent për këta formularë. Nuk dërgohen pyetje për personat
që ende nuk e kanë lidhur Discord-in.

Aktivizimi kërkon migrimin `0162_discord_m2_questions`, deploy të API-së dhe
frontend-it, dhe rinisjen e procesit `primeflow-discord`. Nuk ka dërgim provë
automatik gjatë testeve. Testet e PostgreSQL mund të ekzekutohen me
`M2_TEST_DATABASE_URL` dhe `python -m pytest tests/test_discord_m2_database.py`;
krijojnë dhe fshijnë vetëm një skemë të përkohshme me emër unik.

Shënimet e takimeve përdorin `DISCORD_MEETING_TRANSCRIBE_MODEL=gpt-transcribe`
për audion. Përmbledhjet përdorin `DISCORD_AI_MODEL`; në server është vendosur
`gpt-6-luna`.

## Mira në takimet zanore: vetëm dëgjim

Mira mund të hyjë me identitetin e botit ekzistues në një voice channel të
zakonshëm dhe të marrë shënime pa folur. Aktivizo GitHub Actions variable
`DISCORD_MEETING_NOTES_ENABLED=true` dhe bëj deploy; si parazgjedhje është
`false`. Përdoren token-i i botit dhe `MIRA_NOTES_OPENAI_API_KEY`. Nuk duhet bot i
dytë. Variabla opsionale `DISCORD_VOICE_NODE_BINARY` zgjedh executable-n e Node;
parazgjedhja është `node`. Kërkohet Node >=22.12.

1. Lidhe llogarinë me `/lidh`, pastaj hyr në voice channel-in e stafit.
2. Në kanalin tënd personal përdor `/takimi fillo`. Titulli është opsional.
   Departamenti merret nga llogaria; admin/manager mund të japë UUID-në e një
   departamenti tjetër me parametrin opsional `departamenti`.
3. Mira poston njoftim në chat-in e voice channel-it përpara se të dëgjojë.
   Kërkon `View Channel`, `Connect` dhe `Send Messages` në atë kanal. Nuk
   kërkon lejen `Speak` dhe nuk transmeton audio. Në mungesë të njoftimit ose
   lidhjes së audios, takimi nuk nis si “Po dëgjoj”.
4. Përdor `/takimi mbaro` ose **Përfundo takimin** në kanalin personal.
   Organizuesi mund ta ndalë; admin/manager tjetër duhet të jetë në të njëjtin
   voice channel dhe të përdorë kanalin e vet personal. Komandat përfundohen
   edhe kur përgatitja e shënimeve vazhdon në sfond.
5. Shënimet vijnë në kanalin personal: përmbledhje, vendime, veprime me
   përgjegjës/afat kur janë përmendur dhe paqartësi. Për shënime të gjata
   dërgohet skedar UTF-8. Përdor **Shiko shënimet**, pastaj **Ruaj në PX Notes**.
   Dy klikime nuk krijojnë dy Notes. **Hap PX Notes** hap listën për redaktim.

Nga e hëna në të premte Mira hyn vetë në kanalin 1H. Orari i parazgjedhur
i `DISCORD_1H_AUTO_JOIN_TIMES` është 07:59, 08:10, 09:58, 10:58, 11:48, 13:15, 14:18, 15:58,
sipas `APP_TIMEZONE`. Mira hyn në emër të `DISCORD_1H_AUTO_OWNER_DISCORD_ID`.
Në 08:10 Mira hyn përsëri vetëm nëse nuk ka takim aktiv. Nëse nuk vjen askush,
pret 5 minuta nga hyrja e orës 08:10 dhe 10 minuta në oraret e tjera.
Mira del me `/takimi mbaro` ose 30 sekonda pasi del personi i fundit.
Shënimet e këtyre takimeve ruhen direkt në PX Notes dhe nuk dërgohen në Discord.

Mbahet një takim në një kohë për regjistrues; 1H dhe Mira Zhvillim mund të dëgjohen
njëkohësisht. Pas ndalimit, Mira del nga voice
channel menjëherë; radha lokale e transkriptimit përfundon përpara se të nisë
një takim i ri. Shënimet e ruajtura kanë lejet normale të PX Notes. Teksti i
takimit nuk zbatohet si komandë për detyra. Përmbledhja nuk postohet në kanalin
e përbashkët. Audioja nuk arkivohet; ruhen segmentet e transkriptuara dhe drafti.

Shkëputjet e shkurtra të Discord-it, paketat e audios që nuk dekodohen nga një
folës dhe një segment i vetëm që dështon në transkriptim nuk e ndalin takimin:
Mira rilidhet ose rinis vetëm atë folës; takimi shënohet i pjesshëm në PrimeFlow, pa etiketë në tekstin e shënimeve.
Organizuesi njoftohet dhe dëgjimi ndalet vetëm kur rilidhja dështon (rreth 25 s),
kur askush nuk dekodohet për 30 s, ose kur 3 segmente rresht apo 3 heartbeat-e
rresht dështojnë. Pas një rinisjeje nuk rifillon dëgjimi automatikisht; sesioni
i vjetër shënohet i ndërprerë dhe teksti i marrë mund të përmblidhet. Celery
worker/beat përpunojnë sesionet çdo 30 sekonda; boti dërgon rezultatet private.
Në dështim të përmbledhjes, transkripti mbetet në DB për rikuperim teknik.

Deploy-i përdor migrimin `0152_discord_voice_meetings`, instalimin e kyçur në
`backend/discord-voice` dhe `python scripts/check_discord_voice.py --install`.
Ky kontroll verifikon DAVE/Opus dhe testet lokale pa hyrë në Discord. Mund të
ekzekutosh `python scripts/check_discord_voice.py` vetëm për kontroll importesh.
Node child nuk trashëgon çelësat, token-in e botit apo kredencialet e databazës.

Para përdorimit të rregullt, bëni një takim prove të nisur qëllimisht me dy
folës në shqip: flisni njëkohësisht, njëri të dalë e të rikthehet, ndaleni,
kontrolloni shënimet dhe klikoni ruajtjen dy herë. Kjo verifikon marrjen reale
të audios dhe ndryshimet DAVE; testet me mock nuk e zëvendësojnë këtë provë.

Secili përdorues lidh llogarinë e vet në faqen `/discord` të PrimeFlow. Kodi
njëpërdorimësh vlen 10 minuta dhe përdoret me `/lidh kodi:...` në serverin e ekipit.
Fjalëkalimet dhe tokenët PrimeFlow nuk vendosen në Discord. Një llogari Discord
lidhet me një llogari PrimeFlow; kodi i ri anulon kodin e mëparshëm.

## Ask MIRA në Discord

`/mira pyet pyetja:Çfarë tha GA për Modeco?` kthen përgjigjen private brenda
Discord-it. Mesazhi `@MIRA Çfarë vendosëm për Dantese?` dërgon përgjigjen në DM
kur është aktiv leximi i mesazheve. Kur DM-ja dështon, kanali merr vetëm
udhëzimin për komandën.

Komanda kërkon një llogari Discord të lidhur me një përdorues aktiv të
PrimeFlow dhe përdor vetëm takimet e përpunuara në serverin e konfiguruar.
Përgjigjja jep datën, folësin dhe lidhjen te segmenti i transkriptit.

## Kujtesa e Mira-s

Pas takimit, Mira nxjerr nga transkripti vendimet, udhëzimet, veprimet, pyetjet,
pengesat dhe faktet e rëndësishme. Kur e njëjta çështje diskutohet sërish, Mira
shton një ngjarje me burimin e atij takimi. Mbyllja automatike
kërkon një citim nga transkripti që konfirmon zgjidhjen.

- Për staging, zbato migrimin `0194_mira_memory_evidence` në pipeline dhe vendos
  variablën ekzistuese `MIRA_MEMORY_ENABLED=true` për mjedisin ku po testohet.
  Parazgjedhja është `false`.
- Hyjnë të gjitha takimet, edhe ato të `/takimi fillo` që nuk u ruajtën në PX Notes.
  Përpunimi i ri zbatohet për takimet që hyjnë në radhë pas aktivizimit. Shënimet,
  transkriptet dhe regjistri historik vazhdojnë të jenë të disponueshme sipas lejeve ekzistuese.
- **Mira → Notetaker** shfaq takimet e përpunuara, burimet dhe sqarimet për çdo
  përdorues të autentikuar. Pikat e hapura kanë filtër sipas projektit ose temës.
  Përgjigjet në **Kërkohet sqarim** ruhen si ngjarje me autor, veç transkriptit origjinal.
- **Mira → Kujtesa** shfaq regjistrin e përbashkët. Korrigjimet njerëzore dhe
  ndryshimet e statusit ruhen në historik.
- Shënimet nuk e presin kurrë kujtesën. Një përditësim që dështon provohet deri në 5
  herë; pastaj takimi shfaqet në fund të faqes si "nuk u përfshi" dhe një admin ose
  menaxher mund ta provojë sërish.
- `gh workflow run mira-diagnostics.yml --ref main` tregon `memory_status` për
  takimet e fundit dhe rreshtat `MIRA_DIAGNOSTIC memory` nga Celery worker, pa
  përmbajtje takimesh.

## Mira mban vetë takimet 1H (test)

Mira mund ta mbajë vetë 1H-në. Thërret njerëzit, flet me ta, pyet dhe krijon detyra nga PX Notes.
Në mënyrë parazgjedhëse është joaktive dhe niset vetëm me komandë. Dëgjimi i heshtur më lart
nuk ndryshon: ai vazhdon të transkriptojë si më parë, edhe kur Mira e mban takimin.

**Si funksionon.** Zëri i Mira-s është një bot i dytë Discord, "Mira Host", me token të vetin,
sepse një bot mund të jetë vetëm në një voice channel për server. Mira Host hyn në kanalin 1H dhe
flet përmes OpenAI Realtime (`MIRA_HOST_MODEL`, parazgjedhje `gpt-realtime-2.1-mini`).
Për kthim te modeli i mëparshëm vendos `MIRA_HOST_MODEL=gpt-realtime-2.1` në `backend/.env`
dhe rinis API-n. Transkriptimi OpenAI përdor `gpt-4o-transcribe` me Semantic VAD.
Për transkriptim live me Soniox vendos `MIRA_HOST_SONIOX_ENABLED=true` dhe `SONIOX_API_KEY`
te konfigurimi i botit Discord dhe rinise botin. Çelësi duhet të ketë lejen **Speech-to-text, real-time**.
Soniox `stt-rt-v6` dërgon tekstin e finalizuar të çdo ndërhyrjeje te OpenAI Realtime, që gjeneron zërin e Mira-s dhe thërret mjetet e takimit.
Nëse Soniox nuk mund ta vazhdojë seancën, Mira kalon te transkriptimi OpenAI për pjesën e mbetur të takimit.
Kur dikush flet më shumë se një
"aha" ose "po", ajo ndalet dhe dëgjon. Pas një veprimi, PËRGJIGJA vazhdon sapo përfundojnë të gjitha
rezultatet dhe PËRGJIGJA përkatëse Realtime, pavarësisht rendit në të cilin mbërrijnë.
Mesazhet me shkrim i dërgon boti ekzistues PrimeFlow në kanalet private të `/lidh`.

| Kur | Çka ndodh |
|---|---|
| 5 min para (11:00, 11:50, 14:20, 16:00; jo 10:00) | Secili me detyra 1H në atë slot merr protokollin, detyrat e slotit dhe detyrat në proces / pa progres nga sloti paraprak |
| 6 min para | Mira Host hyn në kanal dhe pret në heshtje (nuk dëgjon dhe nuk flet). Nëse lidhja dështon, provon sërish deri në 3 herë |
| 2 min para | Thirren në 1H Diellza, Gane dhe Elza; Olsa, nëse Elza mungon sot ose s'është kyçur në fillim të slotit. Mira fillon të flasë |
| 2 min para, faza GA | 1) "A ka reply nga GA te detyrat për GA?" (detyrat me simbolin GA, sipas personave). 2) "Notes të reja?": për secilin note "A krijojmë detyrë për dikë?"; kur thonë për kë, detyra 1H krijohet menjëherë. 3) Done dhe Strike të bëra në intervalin e 1H Reports për atë slot (p.sh. 11:00 = 10:00–11:00, nga çdo slot), sipas personave në renditjen e 1H SHTYPI, pa përsëritur çka është lexuar më herët sot. Stafi fillon kur mbaron GA (jo para orës së slotit, e shumta 8 min pas saj) |
| Gjatë gjithë takimit | "Mira, shënoje në PX Notes…": Mira e ruan menjëherë në PX Notes me avatarin e Mira-s dhe e shënon te takimi |
| Stafi | Një nga një sipas renditjes së Common View: së pari detyrat e slotit aktual, pastaj të pambyllurat nga sloti paraprak (në 11:50 nga të gjitha slotet paraprake), pa e diskutuar dy herë të njëjtën detyrë. Hyn direkt në temë dhe pyet vetëm çka mungon: progresin, arsyen e ngecjes, kur vazhdon ose kur kryhet. Në 16:00 edhe detyrat BLLOK. Kur aktualet janë kryer, trajton ende të hapurat para se të pyesë për slotin tjetër. Mira thërret të radhës pak para se të mbarojë personi aktual |
| 11:50, në fund | Rishikimi PM: për secilin detyrat PM të hapura: a vazhdon, a shtyhet ndonjë (për nesër / datë tjetër) dhe pse. Shtyrjet ruhen si shënime të takimit; Mira nuk i ndryshon detyrat |
| Fundi | Transkripti dhe përmbledhja ruhen te faqja **Mira → Takimet 1H** |

Mira merr progresin sipas detyrës: përqindjen e ruajtur dhe strike/done të intervalit të raportit.
Një strike i lexuar te GA mbetet provë progresi për bisedën me stafin, por nuk shpallet përsëri.
Mungesa e një përditësimi nuk provohet si mungesë pune: Mira kërkon sqarim pa akuzuar.
Përqindja është gjendja e ruajtur, jo domosdoshmërisht progres i bërë vetëm në slotin aktual.
Pyetjet janë një nga një; nëse personi e dha tashmë arsyen ose afatin, Mira nuk pyet përsëri.
Nuk përsërit përgjigjet e stafit, hyrjet, ose "super/okej/faleminderit" pas çdo përgjigjeje.
Protokolli i ruajtur vazhdon të vlejë për doc/share screen; rendi i diskutimit është gjithmonë aktual → paraprak.

**Komandat** (vetëm admin/menaxher; edhe nga faqja **Mira → Cilësimet**):

| Komanda | Çka bën |
|---|---|
| `/mira hyr sloti:11:00` | Mira Host hyn menjëherë në kanalin 1H dhe nis takimin për slotin e zgjedhur; nuk aktivizon orarin ditor |
| `/mira mbaj-takimet [deri_ne_ore]` | Mira i mban 1H-të sot, deri në orën e dhënë ose deri në 16:45 |
| `/mira ndalo` | Mira ndalet menjëherë |
| `/mira statusi` | Tregon a është aktive dhe kush është në radhë tani |

Për thirrje manuale zgjidh një slot nga lista: 10:00, 11:00, 11:50, 14:20 ose 16:00.
Komanda `/mira hyr` nuk pret orën e slotit: fillon me GA-në tani dhe kalon te stafi kur faza GA mbaron.
Konfirmimi i kyçjes shfaqet vetëm pasi lidhja zanore është gati. Nëse Mira është duke u kyçur ose mban
një takim tjetër, kërkesa e dytë refuzohet. `/mira ndalo` anulon edhe një kyçje që ende po përgatitet.
Kërkohet llogari aktive e lidhur me `/lidh`, me rol admin ose menaxher në PrimeFlow.
Një slot i mbajtur tashmë atë ditë nuk rihapet dhe historiku nuk mbishkruhet.
Nëse dëshironi vetëm thirrje manuale, mos aktivizoni `/mira mbaj-takimet`; ai mbetet opsioni i orarit automatik.

**Aktivizimi në server**

1. Krijo në Discord Developer Portal një aplikacion të ri "Mira Host". Në tab-in Bot merr token-in.
   Nuk duhen privileged intents.
2. Fto botin në server me lejet View Channel, Connect dhe Speak në kanalin 1H.
3. Shto Actions secrets `MIRA_HOST_BOT_TOKEN`, `MIRA_HOST_OPENAI_API_KEY` dhe variable `MIRA_HOST_ENABLED=true`, pastaj deploy.
   Migrimi `0157_mira_host` krijon tabelat.
4. Sigurohu që Diellza, Gane, Elza, Olsa dhe stafi kanë bërë `/lidh`; kush s'e ka bërë nuk merr mesazhe.
   Emrat e ekipit GA, protokolli dhe minutat për person ndryshohen te **Mira → Cilësimet**.
5. **Knowledge** (Mira → Knowledge): shto strukturën e Primex, rregulloret dhe definimet si tekst
   ose si skedar `.txt`, `.md`, `.csv`, `.json` ose `.docx`. Për PDF, ngjit tekstin manualisht.
   Dokumentet aktive i lexon para çdo takimi brenda kufirit të shenjave; pjesën tjetër e kërkon
   vetëm kur pyetet. Pikat e hapura të Kujtesës hyjnë gjithashtu, kur `MIRA_MEMORY_ENABLED=true`.

## Aktivizimi fillestar

1. Krijo serverin e ekipit në Discord dhe një aplikacion/bot në
   [Discord Developer Portal](https://discord.com/developers/applications).
2. Ftoje aplikacionin në server me scopes `bot` dhe `applications.commands`.
   Lejo `View Channels`, `Send Messages`, `Read Message History`, `Embed Links`
   (për kartat e detyrave) dhe `Manage Channels`.
   Nuk kërkohet leja `Administrator`. Mund të krijosh një kategori për kanalet personale.
   Nëse ndryshohen lejet e një kanali ekzistues, riparimi automatik kërkon
   `Manage Roles`; pa të, boti ndalon dërgimin në atë kanal dhe kërkon korrigjim.
   Leximi normal i detyrave nuk rishkruan lejet që janë tashmë të sakta.
3. Kopjo server ID (Developer Mode në Discord). Ruaj bot token vetëm në
   `backend/.env` të serverit ose në menaxherin e sekreteve; mos e commit-o.
4. Vendos në mjedisin e API-së dhe worker-it:

   ```dotenv
   DISCORD_ASSISTANT_ENABLED=true
   DISCORD_BRIDGE_SECRET=<sekret i rastësishëm, të paktën 32 byte>
   DISCORD_BOT_TOKEN=<bot token>
   DISCORD_GUILD_ID=<server ID>
   DISCORD_CATEGORY_ID=<kategori ID, opsionale>
   DISCORD_AI_MODEL=gpt-5.4-mini
   DISCORD_AGENT_MODEL=gpt-6-luna
   OPENAI_API_KEY=<çelësi OpenAI>
   PRIMEFLOW_API_BASE_URL=http://127.0.0.1:8000
   FRONTEND_URL=https://primeflow.primexeu.com
   APP_TIMEZONE=Europe/Budapest
   ```

   Për sekretin mund të përdorësh `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   Backend-i refuzon të gjitha thirrjet e botit kur integrimi është i çaktivizuar.
   Header-i `X-Primeflow-Discord-Secret` përdoret vetëm midis botit dhe API-së.
   Nëse API-ja ndodhet në kompjuter tjetër, përdor HTTPS.

5. Në folderin `backend`, instalo `python -m pip install -r requirements-discord.txt`.
   Apliko migrimet me `alembic upgrade head`, pastaj rinis API-në dhe ndërto frontend-in.
   Migrimi i ri është `0148_discord_assistant`; nuk i ndryshon tabelat e detyrave.
6. Nise worker-in nga folderi `backend`: `python discord_bot.py`.
   Për PM2 në Windows, me mjedisin e backend-it të konfiguruar:

   ```powershell
   pm2 start discord_bot.py --name primeflow-discord --interpreter python --cwd C:\path\to\Primex-TaskManager\backend
   pm2 save
   ```

   Worker-i është proces më vete; nuk nis nga API-ja. GitHub Actions e
   konfiguron dhe e nis automatikisht pasi API-ja të jetë gati, kur ekzistojnë
   Repository secrets `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID` dhe
   `DISCORD_BRIDGE_SECRET`. Kërkohet edhe `OPENAI_API_KEY` për bisedën e përgjithshme.
   Shënimet e heshtura Discord/desktop dhe kujtesa e punës përdorin vetëm secret
   `MIRA_NOTES_OPENAI_API_KEY`; Host Realtime, përmbledhjet dhe shënimet për person
   përdorin vetëm `MIRA_HOST_OPENAI_API_KEY`. `KUJTESA_OPENAI_API_KEY` i takon vetëm
   botit familjar. Vendosi si GitHub Actions secrets ose në `.env` lokal të injoruar;
   deploy i shkruan në dotenv pa i kaluar përmes shell-it. Nëse çelësi i rolit mungon,
   ai rol çaktivizohet; nuk përdor çelësin e përgjithshëm ose të një roli tjetër.
   Analiza e regjistrimeve dhe veçoritë e tjera AI vazhdojnë me `OPENAI_API_KEY`.
   Biseda e lirë aktivizohet si parazgjedhje: aktivizo Message Content Intent
   edhe në Developer Portal. Deploy-i pret lidhjen reale dhe regjistrimin e komandave.
   Për ndryshime sekretesh, përdor Actions → Primex Auto Deploy → Run workflow
   pasi ky version i workflow-it të jetë publikuar. Variable opsionale
   `DISCORD_ASSISTANT_ENABLED=false` e çaktivizon asistentin në deploy-in vijues;
   `DISCORD_MESSAGE_CONTENT_ENABLED=false` e kufizon në dropdown dhe /pyet.
   Përdor vetëm një worker. API-ja mund të ketë disa procese.
7. Hape `/discord`, gjenero kodin, pastaj përdor `/lidh` në Discord. Rifresko
   faqen për ta parë lidhjen dhe për ta hapur kanalin personal.

## Navigimi: një mesazh, pak klikime

`/detyrat` shfaq titujt e numëruar dhe një buton për secilin numër (20 për faqe).
Klikimi e kthen të njëjtin mesazh në kartën e detyrës; kanali nuk mbushet me
mesazhe të reja. Karta tregon statusin, slotin, afatin dhe sa pika janë kryer në një rresht,
pastaj të gjitha pikat: ✅ ~~të bëra strike~~ (me orën e strike-it) dhe ⬜ të hapura. Teksti i plotë hapet privatisht te
**Më shumë → 📄 Teksti i plotë**.

Butonat kryesorë ndjekin statusin: To Do → **▶ Fillo / ✅ Mbylle**, Në progres →
**✅ Mbylle / ⏸ WFE**, WFE → **▶ Vazhdo / ✅ Mbylle**; gjithmonë **☑ Pikat** dhe
**Hap PrimeFlow**. Menuja **Më shumë** ka Edito, Koment, Mbylle me koment,
Slot/AM–PM, Konfirmim, statuset e tjera, udhëzimin AI, agjentin dhe Rifresko.
**◀ ↩ Lista ▶** lëvizin mes detyrave të ditës. Pas mbylljes hapet vetë detyra
tjetër; nëse PrimeFlow e refuzon mbylljen, karta tregon arsyen.
Pikat, Sloti dhe Konfirmimi hapen në të njëjtën kartë me **← Kthehu**.
Kartat e postuara para këtij ndryshimi vazhdojnë të funksionojnë.

Statuset, formularët dhe zgjedhja e pikave nuk kërkojnë interpretim AI: ndryshimi
i saktë kalon në të njëjtat kontrolle të API-së, versionit të detyrës dhe auditimit.
Te ☑ Pikat mund të zgjidhen disa pika njëherësh për strike ose heqje strike;
listat e gjata kanë faqe prej 25 pikash. Konfirmimi zgjedh personin nga përdoruesit
aktivë. Edito hap titullin, përshkrimin, afatin dhe AM/PM; shënimet e
strike-ve ruhen për tekstin e pandryshuar. Pas ruajtjes përditësohet karta aktive.
Për detyrat me origjinë PX Notes/PX JAV, pikat merren nga shënimi burimor dhe
strike ruhet përmes `PATCH /ga-notes/{id}` ose `PATCH /plan-notes/{id}`, njësoj si
strike manual. Këto rrugë sinkronizojnë detyrat e lidhura dhe historikun e strike-ve.
Përshkrimet e veçanta dhe detyrat pa shënim ruajnë ndryshimet te detyra.
Versioni përfshin tekstin e shënimit; menuja e pikave rifreskohet pas çdo ndryshimi.
Mbyllja (butoni, teksti "mbylle" ose "U krye" te raportimi) bën strike të gjitha pikat
e hapura dhe, kur detyra nuk ka koment, shton komentin "Kryer". Për koment tjetër
përdor **Më shumë → 📝 Mbylle me koment** ose shkruaje te mesazhi. Backend-i zbaton
kushtet e tjera (p.sh. personi i konfirmimit).

**Më shumë → 🤖 Udhëzim për AI**, mesazhet në kanal dhe `/pyet udhezimi:...` mbeten
për kërkesa të lira. `/pyet` punon edhe pa Message Content Intent. Pyetjet sqaruese ruhen
për detyrën aktive. Tekstet shumë të gjata kanë link për hapje në PrimeFlow;
zgjedhja e pikave vazhdon të përfshijë të gjitha pikat përmes faqeve.

Për mesazhe të zakonshme në kanal, aktivizo **Message Content Intent** në Bot
settings të Developer Portal dhe vendos `DISCORD_MESSAGE_CONTENT_ENABLED=true`.
Rinis worker-in. Lejet e Discord-it për aplikacionet e mëdha mund të kërkojnë
miratim për intent-in.

Përdoruesit mund të shkruajnë direkt, pa klikuar më parë. Detyra gjendet nga ajo që
shohin: mesazhi i botit ku bëjnë Reply, përndryshe mesazhi i fundit i botit me detyra
(lista, kujtesa e slotit ose karta), pastaj detyrat e tjera të ditës. "Këtë detyrë"
është detyra e vetme e shfaqur; "detyra 2" ndjek numrat e listës; një fjalë nga titulli
zgjedh detyrën. Kur nuk është e qartë, boti pyet dhe PËRGJIGJA e shkurtër ("e dyta")
e plotëson kërkesën. Rezultati shfaqet si karta e përditësuar e detyrës.

Shembuj:

- `Te përshkrimi bëji strike pikat 1, 3 dhe 5, lëre në progres.`
- `Hiq strike nga pika 2 e titullit.`
- `Bëje WFE dhe shto komentin: Presim përgjigjen e klientit.`
- `Dërgoje për konfirmim te LH.`
- `Ndrysho afatin në nesër ora 11:00 dhe periudhën AM.`

Numrat e pikave referojnë listën që shfaq boti. Nëse titulli dhe përshkrimi kanë
numra të njëjtë, asistenti kërkon të sqarohet fusha. `WFE` përdor statusin real
`WAITING_CLIENT`. Mbyllja përdor `DONE`; validimet ekzistuese mund të kërkojnë
koment përfundimi ose person konfirmimi. Asistenti nuk kalon këto validime.

Përveç statuseve dhe strike-ve, mjetet mbulojnë fushat e editimit të detyrës,
komentin personal, checklist items që janë të aksesueshme, slotin sipas datës,
markerët, heqjen nga dita, deaktivizimin dhe fshirjen. Veprimet që kërkojnë rol
manager/admin refuzohen për staff, njësoj si në PrimeFlow. Nuk krijohen dokumente,
nuk ekzekutohet kod dhe nuk thirren endpoint-e arbitrare nga modeli.

## Delegimi te agjenti: hulumtim dhe përgatitje materialesh

Në kartën e detyrës, **Delegoja agjentit** hap zgjedhjen e detyrës së plotë ose
të një pike nga titulli/përshkrimi. Zgjidh **Hulumtim në internet** për rezultate
me burime ose **Përgatit tekst / analizë** për draft nga konteksti i detyrës.
Plotëso udhëzimin dhe rezultatin që pret. Formularët punojnë edhe pa Message
Content Intent. Përzgjedhësit e pikave kanë faqe me deri 25 zgjedhje.

Shembull: zgjidh pikën “Hulumto konkurrentët”, pastaj kërko “Krahaso 5 kompani
në Gjermani, me shërbimet kryesore dhe linket e burimeve”. Për draft mund të
kërkosh “Përgatit tekstin e ofertës nga kërkesat e përshkrimit; listo veçmas
informacionin që ende mungon”.

Punët ruhen në `discord_agent_runs` dhe shfaqin gjendjen aktuale: në radhë,
duke punuar, gati për kontroll, dështoi ose anuluar. **Rezultatet AI** në kartë
hap historikun, edhe pas rinisjes së botit. **Rifresko rezultatin** lexon gjendjen
nga databaza. Rezultatet e gjata dhe lista e plotë e burimeve bashkëngjiten si
skedar `.txt`; burimet shfaqen edhe si linke të klikueshme në Discord.

**Prano rezultatin** ruan pranimin. **Prano dhe shëno pikën të kryer** përdor API-në
ekzistuese të detyrës për strike dhe auditim. Nëse detyra/pika ndryshoi ndërkohë,
shënimi refuzohet dhe rezultati mbetet për kontroll. Pranimi i punës së një
detyre të plotë nuk e mbyll detyrën; përdor **Mbylle** me validimet normale.
**Kërko ndryshime** krijon një punë të re me rezultatin paraardhës si kontekst.
**Anulo** kërkon ndalimin; nëse OpenAI kishte përfunduar ndërkohë, ruhet rezultati
real. Boti nuk pretendon anulim të një pune tashmë të përfunduar.

Modeli i agjentit është `DISCORD_AGENT_MODEL=gpt-6-luna`, i pavarur nga modeli i
interpretimit të komandave. Aplikacioni nuk vendos kufi monetar, limit ditor,
kufi tokenësh ose numri kërkimesh. Vazhdon të zbatohet konfigurimi dhe aksesi i
llogarisë OpenAI. Nuk ka kalim automatik në një model tjetër kur mungon aksesi.
GitHub Actions pranon variable `DISCORD_AGENT_MODEL`; pa të përdor `gpt-6-luna`.

Kërkohet migrimi `0149_discord_agent_runs`, API-ja, Celery worker, Celery beat
dhe një worker Discord. Celery kontrollon punët çdo 30 sekonda dhe boti kontrollon
rezultatet çdo 30 sekonda. Ekzekutimi përdor OpenAI Responses në background me
`store=true`: konteksti/rezultati ruhen nga OpenAI sipas politikës së projektit,
dhe rezultati ruhet gjithashtu në PostgreSQL. Dërgimi në Discord përdor tokenin
e botit, jo interaction-in që mund të ketë skaduar.

Revokimi i lidhjes ose heqja e caktimit ndalon aksesin/dorëzimin dhe kërkon
anulimin e punëve aktive. Rinisja vazhdon leximin e OpenAI response ID ekzistues.
Nëse nisja mbetet e paqartë pas timeout-it pa response ID të ruajtur, puna nuk
përsëritet automatikisht: kontrollo aktivitetin e projektit OpenAI para se të
nisësh një punë të re. Kjo shmang kërkesa të dyfishta me pagesë. ID-të që mbërrijnë
vonë ruhen për anulim të riprovueshëm. Celery duhet të ketë akses shkrimi në
`backend/.discord-agent-recovery/`; kjo dosje ruan vetëm ID rikuperimi dhe duhet
të ruhet gjatë rinisjeve/deploy-it, që ndërprerjet e databazës të mos humbin ID-të.
Dorëzimi përdor
nonce dhe marker të qëndrueshëm në mesazhet e botit për rikuperimin pas ACK të
humbur; nuk premtohet exactly-once në çdo gabim platforme.

Versioni i parë hulumton dhe përgatit përmbajtje. Dërgimi real i email-eve,
publikimi, blerjet, ekzekutimi i kodit dhe leximi i bashkëngjitjeve/dokumenteve
private të kompanisë kërkojnë integrime të tjera. Konteksti përmban vetëm
titullin, përshkrimin, objektivin dhe komentin e vetë përdoruesit.

Për verifikim pa shpenzim OpenAI përdor testet e simuluara:
`python -m unittest discover -s tests -p "test_discord*.py" -v` dhe
`python -m unittest tests.test_migration_graph -v`, nga `backend`.

## Orari dhe përzgjedhja

Nga e hëna në të premte, në `APP_TIMEZONE`:

| Ora e pyetjes | Detyrat |
|---|---|
| 10:00 | Sloti 10:00 |
| 11:00 | Sloti 11:00 |
| 14:20 | Sloti 14:20 |

Mesazhet personale 1H dërgohen vetëm në këto tri orare. Raportet e 11:50 dhe
16:00, si edhe kujtesat e vjetra AM/PM, janë hequr nga ky dërgim; M2 dhe M3
vazhdojnë në rrjedhat e tyre të veçanta. Slotet e planifikimit dhe raportimet
historike mbeten të ruajtura.

Në fillim të secilit slot 1H, çdo staf aktiv me Discord të lidhur dhe kanal personal
merr pyetjet që vlejnë për detyrat e atij sloti, pavarësisht pranisë në kanalin zanor
dhe nga aktivizimi i Mira Host. Mesazhi ruan @personin, orën, ngjyrën, titullin dhe
butonin **🎧 Kyçu në takimin 1H** (`DISCORD_1H_VOICE_CHANNEL_ID`). Plani i slotit ruhet
kur përgatitet dërgimi: detyrat e një sloti tjetër nuk shtohen automatikisht.

Ka vetëm tri pyetje automatike:
- IN_PROGRESS: “A ke me vazhdu me [detyrën]?” Vetëm nëse Due është sot në zonën
  `APP_TIMEZONE`, shtohet “Kur pritet me u kry?”. Pa Due, me afat të kaluar ose me afat
  në ditë tjetër nuk kërkohet koha e përfundimit.
- TODO: “Pse s’ke vazhdu me [detyrën]? Kur vazhdon?”
- Gjithmonë, që në mesazhin e parë bashkë me pyetjet e tjera: “Me çka ke me vazhdu
  në slotin tjetër?”. Kjo pyetje është e pavarur nga përgjigjet dhe statuset e detyrave.

Edhe pa detyra në slotin aktual dërgohet pyetja e vazhdimit. Lista përzgjedhëse përmban
detyrat aktuale në proces, detyrat aktive të sloteve pasuese të sotme dhe detyrat TODO
nga sloti aktual / slotet paraprake. Nuk përfshin DONE, WFE, pritje konfirmimi ose
detyra pa slot. Përzgjedhja e një ose disa detyrave ruhet menjëherë; faqet mbi 25
opsione ruajnë edhe zgjedhjet e faqeve të tjera. **Raporto** lejon tekst të lirë për vazhdimin,
ku shënohet edhe mungesa e një vazhdimi. Përzgjedhja është vetëm plan vazhdimi:
nuk ndryshon statuset, slotet ose afatet e detyrave. Lista verifikohet përsëri në ruajtje.

**Raporto** bashkon përgjigjen për detyrën, kohën e vazhdimit/përfundimit dhe një fushë
opsionale për vazhdimin. Një përgjigje për detyrën ruhet në të njëjtin transaksion si
raportim 1H dhe si shtesë te komenti i personit në detyrë, me datën dhe slotin.
Komentet e mëparshme ruhen; ridërgimi i të njëjtit ndërveprim nuk shton kopje.
Edhe Reply te karta ruhet në të dy vendet. Kur nuk ka detyrë aktuale, teksti i
vazhdimit ruhet vetëm në raportim. Vazhdimi bosh mban zgjedhjen ekzistuese nga lista.
Shkrimi i një date në përgjigje nuk ndryshon afatin e detyrës.
**Progres / strike**, **U krye** dhe **Shtyje** përdorin veprimet ekzistuese.
Shtyrjet ndjekin formularin dhe konfirmimin ekzistues të Diellzës. Çdo veprim lexon
gjendjen e fundit; ndryshimi i përgjigjes ruan edhe historikun origjinal.
Te zgjedhja e arsyes së shtyrjes, **← Kthehu te raportimi** rikthen kartën 1H pa
dërguar kërkesë për shtyrje dhe pa ndryshuar detyrën.
Pa raportim, pyetja mbetet pa përgjigje. Nuk ka buton **Kalo**.
**Raporto**, **Progres / strike**, **U krye**, **Shtyje** dhe **Kyçu në 1H** janë
në të njëjtin rresht; lista e vazhdimit shfaqet poshtë. Kartat 1H mbeten të përdorshme gjatë ditës.

Ndryshimet e detyrave në PrimeFlow rifreskojnë automatikisht kartat ekzistuese 1H
brenda rreth 30 sekondave, pa dërguar mesazhe ose njoftime të reja. Rifreskimi ruan
përgjigjet dhe historikun, lexon statusin, titullin, progresin, komentin dhe afatin aktual.
Për një detyrë DONE tregohet **E kryer** dhe hiqen veprimet për mbyllje/shtyrje.
Mesazhet e fshira nuk rikrijohen dhe kartat pa kontrolle aktive mbeten të arkivuara.

Te **Mira → Takimet 1H**, përgjigjet shfaqen sipas datës, slotit, personit dhe detyrës:
gjendja në fillim/aktuale, PËRGJIGJA, koha e pritshme, historiku i veprimeve dhe shtyrjet
në pritje/konfirmuara/refuzuara. Slotet shfaqen edhe kur nuk ka takim të udhëhequr me zë.
Migrimi `0170_discord_one_h_reports` shton arkivin JSONB në `discord_reminders`.

AM/PM vazhdon me **Fillo raportimin**, **U krye / Vazhdon / WFE / Kalo** dhe mbylljen
e disa detyrave njëherësh. Validimet e statusit, komentit dhe konfirmimit mbeten në API.

Përzgjedhja përdor dritaren ditore të API-së `/api/tasks`, assignee-n aktual dhe
detyrat aktive (edhe të kryerat për pyetjen e slotit tjetër). Sloti specifik i datës ka përparësi ndaj slotit
bazë. AM/PM përdor `finish_period`. Në 16:05 lexohet ende dita aktuale; ndryshimi
i slotit vazhdon të ndjekë rollover-in ekzistues në 16:00.

Worker-i kontrollon çdo 30 sekonda. Ka dritare rikuperimi 5 minuta, që një rinisje
e shkurtër të mos humbë kujtesën. Nuk ridërgohen kujtesat e vjetra pas kësaj
dritareje. Regjistri unik `link/day/bucket`, lease-i dhe nonce-t Discord shmangin
ridërgimin në retry-t e zakonshme. Nuk premtohet delivery exactly-once për
ndërprerje të gjata ose gabime të platformës.

## Kujtesat e takimeve

Pjesëmarrësit e zgjedhur te **Participants & reminder** në PrimeFlow marrin kujtesën
edhe në kanalin e tyre personal në Discord, me përmendje (@) që Discord-i të bjerë
si njoftim në telefon/desktop. Vlen koha e kujtesës së takimit (p.sh. 15 minuta
para), si dhe anulimet dhe përsëritjet, njësoj si njoftimet në shfletues.

- **Takim i jashtëm:** "🔔 Takim pas N min", me butonin **🔗 Hap takimin** kur
  takimi ka link.
- **Takim i brendshëm:** kujtesa para takimit dhe, kur fillon, "🔴 Takimi po fillon
  tani" për secilin pjesëmarrës, me **🎧 Hyr në 1H** dhe **🎧 Hyr në Mira Zhvillim**
  në një rresht, sipas `DISCORD_1H_VOICE_CHANNEL_ID` dhe
  `DISCORD_AI_AGENT_VOICE_CHANNEL_ID`. Kur mungon kanali 1H, përdoret lidhja zanore
  e përgjithshme si rezervë.
- **Pas takimit:** kur mbaron takimi (sipas orës së përfundimit; pa të, 30 min pas fillimit)
  secili pjesëmarrës merr "❓ A u mbajt takimi?" me **✅ Mbajtur / ✖ Anuluar**. Zgjedhja ruhet
  njësoj si kolona Mbajtur/Anuluar te Common View, dhe pyetja te pjesëmarrësit e tjerë
  përditësohet me përgjigjen dhe emrin e personit që e shënoi. Nëse statusi është vendosur
  tashmë në Common View, pyetja nuk dërgohet. Pyetja dërgohet brenda 2 orëve pas përfundimit.
- Kujtesa liston edhe pjesëmarrësit e tjerë. Personat pa llogari Discord të lidhur
  marrin vetëm njoftimin në PrimeFlow.

**Krijimi nga chat-i:** p.sh. "krijo tak int për nesër ora 15 me unë, endi, rinesa, gane".
Boti kupton llojin (TAK INT / TAK EXT), datën dhe orën, pjesëmarrësit (emri, mbiemri ose
username; "unë" = vetë personi), titullin, platformën dhe linkun kur jepen. Kur mungon ora,
lloji ose një emër nuk është unik, pyet; PËRGJIGJA e shkurtër vazhdon draftin. Para ruajtjes
shfaqet karta me **✅ Krijo takimin / ✖ Anulo**. Takimi krijohet përmes `POST /api/meetings`
me lejet e personit, në departamentin e tij. Nëse orari përputhet me 1H, boti i tregon
përplasjet dhe ofron **Krijo gjithsesi**. Kujtesa standarde (15 min) vlen menjëherë.

Discord nuk lejon që një bot të nisë thirrje telefonike/zanore; "thirrja" është
përmendja me njoftim dhe butoni për t'u futur në kanalin zanor. Kërkohet migrimi
`0150_discord_meeting_alerts`. Pa të, kujtesat e takimeve nuk dërgohen, por
kujtesat e detyrave vazhdojnë normalisht.

## Njoftimi për push: `/push`

Kushdo me llogari të lidhur shkruan `/push` (opsionale `minuta`, parazgjedhje 5, dhe `shenim`)
para se të publikojë PrimeFlow. Të gjithë të tjerët marrin në kanalin personal, me përmendje,
një njoftim se PrimeFlow po përditësohet dhe se ndryshimet gjatë asaj kohe mund të mos ruhen.
Kur deploy-i e rinis botin me version të ri (`APP_BUILD_SHA` ndryshon) brenda 45 minutave,
të gjithë marrin automatikisht "✅ PrimeFlow u përditësua" (një herë, edhe pas disa `/push`).
Çdo `/push` dërgon njoftimin, pa kufi kohe. Njoftimet ruhen te `discord_actions`.

Push-et në `main` dhe nisjet manuale të workflow-t kanë edhe
[njoftim automatik të deployment-it](discord-deployment-notices.md): paralajmërim
7 minuta në çdo kanal personal aktiv para ndalimit të shërbimeve dhe rezultat në
fund të workflow-t. Ky mekanizëm është i ndarë nga `/push` manual.

## Identiteti, lejet dhe historiku

API-ja kontrollon serverin, Discord user ID dhe channel ID bashkë. Detyra duhet
t'i jetë caktuar përdoruesit dhe të jetë aktive. Boti kontrollon dhe riparon
lejet e kanalit para dërgimit. Pronari dhe administratorët e serverit mund t'i
shohin kanalet sipas modelit të lejeve të Discord-it.

API-ja ekzekuton mjetet me identitetin aktual PrimeFlow dhe përmes endpoint-eve
ekzistuese. Strike-t regjistrohen nga mekanizmi ekzistues, përfshirë datën dhe
aktorin; nuk shkruhen drejtpërdrejt në tabelat e detyrave. Teksti i detyrave
trajtohet si të dhëna në prompt dhe mjetet kanë lista të kufizuara veprimesh.

`discord_actions` ruan ID-në e komandës, përdoruesin e lidhur, detyrën,
udhëzimin, gjendjen para veprimit dhe rezultatin. Një ID Discord nuk ekzekutohet
dy herë. Komandat e ndërprera në `PROCESSING` duhen kontrolluar në PrimeFlow
përpara se të dërgohet komandë e re. Komandat me disa endpoint-e nuk janë një
transaksion i vetëm: kur një veprim i mëvonshëm dështon, boti raporton pjesën e
zbatuar dhe gabimin. Nuk pretendon rollback.

Përdoruesi mund ta revokojë lidhjen menjëherë në `/discord`. Kujtesat ndalen dhe
komandat refuzohen. Revokimi nuk fshin mesazhet historike në Discord.

## Verifikimi lokal

`python -m unittest discover -s tests -p "test_discord*.py" -v`, nga `backend`,
mbulon testet e botit, kartave, veprimeve direkte dhe deploy-it pa lidhje me
Discord/OpenAI/databazën. Instalo varësitë opsionale
për të përfshirë testet e worker-it. `npm run build` dhe lint-i i faqes së re
kaluan. Kontrolli i plotë TypeScript dhe lint-i i sidebar-it raportojnë gabime
ekzistuese jashtë integrimit. Migrimi nuk është aplikuar në databazën reale;
hyrja me botin dhe rrjedha reale duhen verifikuar pas konfigurimit të Discord-it.

## Referenca teknike

### M2: vazhdimi në PM dhe kërkesat për shtyrje

Shtyrjet nga **M3** përdorin të njëjtin konfirmim të Diellza Veliut. Formulari
shfaq vetëm datat Start/Due dhe komentin. Pas dërgimit, karta tregon **Në pritje
të Diellzës**; detyra nuk ndryshon deri në konfirmim. Refuzimi i mban datat
ekzistuese. PËRGJIGJA M3 dhe kërkesa ruhen bashkë; një ridërgim nuk krijon dy
kërkesa. Vendimi rifreskon kartën M3 të kërkuesit. Kërkesat e vjetra dhe shtyrjet
e përfunduara më parë ruhen si histori.

Butoni **Kërko shtyrje** gjendet edhe te kartat e zakonshme të detyrave të hapura
nga `/detyrat`, në çdo orar dhe për AM/PM. Këto kërkesa nuk varen nga pyetja M2:
zgjedhja e datave, arsyeja dhe komenti kalojnë te e njëjta Diellza Veliu për
konfirmim. Vendimi njoftohet një herë në kanalin personal, pa publikuar komentin.
Kërkohet edhe migrimi `0167_discord_task_postponements`. Historiku i kërkesave M2 ruhet.
Pas zgjedhjes së arsyes, formulari hap Start dhe Due me datat aktuale dhe komentin
e detyrueshëm, pa pyetje për llojin e datës. Gjendja në pritje përditëson të njëjtin mesazh
të detyrës. **Kthehu te detyra**
rikthen kartën pa krijuar mesazh tjetër. Emri dhe datat aktuale mbeten të dukshme
gjatë procesit; komenti i dërguar nuk publikohet në mesazhin e kërkuesit.

Në ditët e punës, nga 11:45 deri në 12:00, pyetja **A vazhdon në PM?**
dërgohet për çdo detyrë të hapur të planifikuar për PM (përfshirë AM/PM)
brenda intervalit Start–Due të ditës. Përfshihen edhe detyrat **None (all day)**,
që ruhen me AM/PM bosh, si TODO ashtu edhe në progres. Detyrat vetëm AM nuk përfshihen në këtë pyetje.
Përgjigjet PO/JO dhe komentet ruhen veçmas nga dorëzimi M2, në seksionin 7 të raportit.
PO hap një koment opsional; JO kërkon shpjegim. Mesazhi ekzistues përditësohet pa
publikuar komentet e punonjësit në kanal.

**Kërko shtyrje** lejon ndryshimin e Start, Due, ose të dyjave në të njëjtin formular;
fushat e pandryshuara ruhen siç janë. Komenti është i detyrueshëm dhe arsyeja
zgjidhet nga kodet standarde të platformës. Propozimi ruhet në pritje; detyra ende
nuk ndryshon. Diellza Veliu (`diellza.veliu`), në kanalin e saj personal Discord,
merr datat aktuale, datat e propozuara, arsyen dhe komentin, me butonat e konfirmimit/refuzimit.
Vetëm konfirmimi i saj e zbaton ndryshimin përmes rrjedhës normale të detyrave,
me auditimin dhe arsyen/komentin e shtyrjes. Refuzimi i lë datat të pandryshuara.
Nëse datat, përgjegjësit ose grupi ndryshojnë ndërkohë, kërkesa vjetrohet dhe nuk
mbishkruan ndryshimet e reja. Konfirmimi dhe datat ruhen në të njëjtin transaksion.

Kërkohet migrimi `0163_discord_m2_approvals`. Njoftimet e konfirmimit vazhdojnë
edhe jashtë intervalit të mbledhjes së pyetjeve. Tabela `discord_m2_postponements`
ruan propozimin, vendimin dhe marrjen e njoftimeve, që rinisja e botit të mos
humbasë kërkesat në pritje. Komenti i shtyrjes shfaqet në kolonën **Komenti**;
**Koment manual** mbetet i pavarur.

- [Discord interactions](https://github.com/discord/discord-api-docs/blob/main/developers/interactions/receiving-and-responding.mdx)
- [Discord permissions](https://github.com/discord/discord-api-docs/blob/main/developers/topics/permissions.mdx)
- [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

# Shared meeting controls

`DISCORD_MEETING_CONTROL_CHANNEL_ID` identifies the `mira-kontrolli` text channel.
The primary bot owns the 1H panel; Mira Zhvillim owns the Mira Zhvillim panel. Each
panel starts its fixed configured voice channel even when the person pressing
Start is not in voice. Start/Stop/Save actions require an enabled Discord link
and an active PrimeFlow account, and are recorded in `audit_logs` with the actor.
Another linked colleague can stop or save the shared meeting. Concurrent saves
use the existing session row lock and return the same note.
Start, Stop, View and Save confirmations in this shared channel are public to
everyone who can see the channel. Only the refresh receipt stays ephemeral.

Panels refresh automatically and their stable component IDs survive restarts.
Within the existing 15-second panel polling cycle, a new ordinary channel message
moves both controls below the conversation. Each bot replaces and removes only
its own old panel after the new one has been sent. The bots ignore each other's
panels so idle polling never causes repeated reposts. Restarts rediscover panels
and remove only duplicate controls, preserving meeting notes and conversation.
Panel creation and repositioning suppress Discord notifications (`silent=True`).
The separately scheduled meeting invitations continue to notify their recipients.
The configured shared channel also accepts `/takimi fillo`, `/takimi mbaro`,
`/mira-zhvillim fillo`, and `/mira-zhvillim mbaro`. The 1H scheduler posts its recordings
to this channel when configured. Saved notes appear under Mira → Shënimet,
in the existing 1H / Mira Zhvillim groups. Personal recordings keep their private
notes; the common panel can stop an active recording in its fixed voice, but
cannot read or save its personal notes. The speaking Mira Host is separate.

Mira Host can also be controlled from `mira-kontrolli` by any active linked
PrimeFlow staff member: `/mira hyr sloti:14:20` starts one meeting immediately,
`/mira mbaj-takimet` enables the existing daily host schedule, and `/mira ndalo`
stops the host and disables that schedule. A colleague can stop a host started
by someone else. These confirmations are public in the shared channel and do
not require the caller to join voice. Outside the shared channel, host start
and stop commands keep the existing admin/manager requirement. The two silent
recorders continue independently.

Mira Zhvillim invitations run on weekdays at 08:05, 12:00 and 16:10 in the app timezone.
The four configured development recipients (Rinesa, Elsa, Endi and Laurent) receive
the invitation in their personal PrimeFlow text channels from Mira Zhvillim,
with a link to the Zhvillim voice channel. The Windows tasks
`PrimeFlow-AIAgent-0805`, `PrimeFlow-AIAgent-1200` and `PrimeFlow-AIAgent-1610`
run `C:\PrimeFlowOps\AIAgentReminders\run.py` with the corresponding slot.
That persistent directory holds the task settings and the installed reminder
service. Verified backend releases update the installed `service.py` from
`backend/app/services/discord_ai_agent_reminders.py`. The script source is
`backend/scripts/discord_ai_agent_reminders.py`.
It uses the independent bot's existing private token file. The durable
`AI_AGENT_HH:MM` reminder buckets prevent duplicate invitations after restarts;
only a five-minute current-time window is eligible, with no past-slot backfill.
Before each due slot, the worker verifies the four personal channels and restores
the Mira Zhvillim bot's access if a channel privacy repair removed it. HTTP delivery
failures include the recipient, status and Discord error in the slot log.

## Mira Host conversation and delivery

Work meetings use `gpt-realtime-2.1`, voice `marin`, and low reasoning effort.
The model is validated by backend settings and written explicitly by the deployment
configuration script. Mira's settings page reports the backend model, voice and
prompt version; an existing session retains the configuration it started with.
The voice worker reports ready only after both Discord and Realtime are connected.

The host exposes tools for the current phase only. Staff discussion follows current
tasks, earlier unfinished tasks, then blocked tasks where applicable. Facts are saved
per person/task, separately from the task status. Each open task must have discussion
evidence or an explicit unclear flag before its turn can finish normally. One short
clarification is requested for unclear speech; missing facts must not be invented.
The configured person budget defaults to two minutes, with a warning 15 seconds
before the limit and at most 30 seconds for wrapping up. Overruns are labelled
`TIMEOUT`; absent people are deferred and invited again, never counted as reported.

Task creation from PX Notes requires a prepared proposal, its complete spoken
playback and a later affirmative utterance from an identified GA participant.
Unknown/mixed speakers cannot authorize writes. Audio attribution follows uploaded
audio offsets; it does not assume that the loudest packet at event-arrival time
belongs to the person who answered. The original note content is retained in full.
Done/Strike announcements are marked read only after matching, successful audio
playback. Interrupted announcements remain eligible for a later reading.

Transcript lines have stable IDs, are uploaded in batches and are deduplicated on
retry. Pending lines and timing samples are spooled under the ignored directory
`backend/.mira-host-recovery/`; preserve this writable directory across restarts.
Recovery runs on the next controller tick. No database migration is needed.
Managers can inspect generated-audio latency in meeting details. This measures
uploaded end-of-speech to first generated audio, including endpointing and tool
waits; Discord delivery/playback time is additional. Tool durations are also stored
as PERFORMANCE events. Tests use synthetic audio and mocks; a real Albanian voice
check after deployment is needed to assess pacing and pronunciation.

Mira Host also monitors response liveness independently of the person budget.
When automatic VAD misses a reply while a previous response is active, a fallback
checks after 900 ms. Tool continuations wait 500 ms after speech, instead of 1.2 s.
A request or response with no generation progress for eight seconds is cancelled
and recovered, at most twice. Repeated failure is reported as `response_stalled`
instead of leaving the meeting silent. Late events from cancelled responses cannot
release a newer response or execute its tools. Client metadata identifies retries.
Normal speech, playback, explicit user pauses and pending writes are respected.
A silent noise response cannot consume a continuation owed after a tool result;
the active person's identifiable answer can also trigger a single clarification.

Tool lookups have an eight-second deadline and writes a twelve-second deadline.
A timed-out write is explicitly unconfirmed and is never automatically replayed;
recovered duplicate dictations from the same utterance reuse the previous result.
An uncertain handoff reads `/turns/current` under the meeting lock, rather than
advancing again. Discord invitations run in bounded background tasks so a slow
notification does not hold the conversation. The work model stays
`gpt-realtime-2.1`. The Realtime response lifecycle and automatic VAD behavior are
documented in the [official OpenAI guide](https://developers.openai.com/api/docs/guides/realtime-conversations).

## Repeatable Mira Host test mode

Use `/mira hyr sloti:14:20 test:true` in `mira-kontrolli` for a rehearsal. Any
listed slot can be selected at any hour, including a slot already held today.
Each manual rehearsal gets a separate TEST meeting; a connection retry reuses
that test ID. Normal `/mira hyr sloti:14:20` keeps the one-real-meeting-per-slot rule.
Authorization is the same as normal manual entry. Scheduled requests cannot
create test sessions. The OpenAI model remains `gpt-realtime-2.1`.

Rehearsals use today's real slot tasks as context, but task creation and PX Notes
are simulated and saved only as events in that test. They do not convert source
notes, mark global Done/Strike announcements read, link the real recorder, enter
normal Mira Notes, or replace the real slot's Discord reports. Test summaries and
transcripts remain in meeting history with a TEST label. The tester may play each
participant; the host sends no rehearsal invitations and does not defer absent staff.

`/mira ndalo` during a test stops that test without disabling the existing daily
schedule. Real meetings take priority in every slot: both a due scheduled meeting
and an authorized normal `/mira hyr` interrupt an active or still-connecting test.
Tests cannot interrupt a real meeting. The test voice worker closes before the
real worker joins, with at most three seconds for graceful shutdown before being
killed. Test history uploads and transcript recovery run in the background so
they do not hold up real joins. The independent silent recorders keep their
existing controls.

Deploy the backend migration `0181_mira_host_test_mode` before restarting the host
worker. It adds `is_test` and scopes the unique date/slot index to real meetings.
Older meetings remain real by default. No real meeting rows are reset or deleted.

## Proactive Notes, Albanian pronunciation and staff presence

The GA Notes step fetches open Notes without an initial permission question. Its
first result includes a speech-ready reading of the first note and one question
about whether it should become a task. Later notes are discussed individually;
an empty list advances directly to Done/Strike. The reading response disables
tools for that response only, preserving the existing fresh GA confirmation
requirement for task creation.

Speech-only fields spell known codes and person initials in Albanian (FG as
`fë gë`, PDF as `pë dë fë`). Source titles, saved dictations, IDs and task-creation
arguments remain intact. The prompt also requests clear articulation, short
pauses and direct transitions. This follows OpenAI's
[pronunciation and tool-use guidance](https://developers.openai.com/api/docs/guides/voice-prompting)
and the per-response `tool_choice` options in the
[Realtime client reference](https://developers.openai.com/api/reference/resources/realtime/client-events).

For real meetings the controller supplies a voice-channel presence snapshot at
each handoff. Absent linked staff are deferred together, their names are announced
and the next present person is selected in the original order. Someone who leaves
during their turn is deferred on the next presence check (normally within five
seconds), without the former thirty-second wait. Deferred staff may report if
they join while the meeting continues; a meeting with only absent staff remaining
uses a five-second grace period rather than waiting a minute. An unlinked Discord
identity is not evidence of absence. TEST MODE bypasses this presence filtering.

Restart both the backend API and the Discord controller/voice worker to load
these corrections. No additional database migration is introduced here. Automated
checks use mocks and synthetic audio; Albanian pronunciation and conversational
pacing still need a listening check in a test meeting with `gpt-realtime-2.1`.

## Mira Javor Short

Përdor një aplikacion Discord me identitet të veçantë dhe një kanal zanor
PX JAV SHORT. Aplikacionit i duhet `View Channel`, `Connect` dhe `Send Messages`
në kanalin zanor. Te `mira-kontrolli` i duhen `View Channel`, `Send Messages`,
`Embed Links` dhe `Read Message History`.

Në serverin e deployment-it, vendos `DISCORD_PX_JAV_SHORT_BOT_TOKEN` dhe
`DISCORD_PX_JAV_SHORT_VOICE_CHANNEL_ID` te `C:\PrimeFlowOps\MiraPxJavShort\.env`.
`DISCORD_PX_JAV_SHORT_ENV_FILE` mund të caktojë një vend tjetër. Konfigurimi i
backend-it merr vetëm ID-në e kanalit. Token-i lexohet nga procesi i botit.
Deployment-i e nis `primeflow-discord-px-jav-short` kur ky skedar ekziston dhe
shënimet zanore dhe `mira-kontrolli` janë të konfiguruara.

Nga `mira-kontrolli`, shtyp “Fillo” te paneli PX JAV SHORT ose përdor
`/px-jav-short fillo`. Ndalo me “Përfundo” ose `/px-jav-short mbaro`.
Paneli hap javën përkatëse në Weekly Planner Short. Kolona “Nga transkripti”
shfaq diskutimet sipas pyetjes, me lidhje te segmenti burimor.

## Mira Takime Interne

Boti nis regjistrimin brenda tre minutave nga ora e planifikuar e TAK INT në
PrimeFlow dhe del në fund të intervalit ose kur seanca shënohet Mbajtur apo
Anuluar. Pa orë mbarimi, përdor intervalin standard prej 30 minutash. Kur
disa takime konkurrojnë për të njëjtin kanal, GA ose administratori zgjedh
takimin nga detajet në PrimeFlow ose me `/tak-int fillo` te `mira-kontrolli`.
Para se të dëgjojë, boti dërgon njoftim në TAK INT. Transkripti, përmbledhja,
vendimet dhe veprimet ruhen te ID-ja dhe data e seancës.

Në `192.168.10.8`, ndal dhe çaktivizo detyrën e vjetër të Task Scheduler
`PrimeFlow-MiraTakimeInterne` para aktivizimit të procesit
`primeflow-discord-tak-int`. Vetëm ky proces PM2 duhet ta përdorë token-in e
botit. Në `C:PrimeFlowOpsMiraTakimeInterne.env` vendos:

```dotenv
DISCORD_TAK_INT_ENABLED=true
DISCORD_TAK_INT_VOICE_CHANNEL_ID=1577237260888178728
DISCORD_TAK_INT_OWNER_DISCORD_ID=<Discord ID i një administratori PrimeFlow të lidhur>
DISCORD_TAK_INT_BOT_TOKEN=<token-i i aplikacionit>
```

Përdor `View Channel`, `Connect` dhe `Send Messages` te TAK INT dhe
`View Channel` te `mira-kontrolli`. Aktivizo edhe konfigurimin ekzistues
të regjistrimit Discord dhe çelësin e përpunimit Mira Notes. Ekzekuto migrimet
përpara nisjes së release-it të ri. Pas aktivizimit, planifiko një takim provë
dhe verifiko njoftimin, hyrjen, ndalimin dhe transkriptin te detajet e seancës.

Pas ndërrimit të token-it në skedarin privat, rinis procesin
`primeflow-discord-tak-int`.
