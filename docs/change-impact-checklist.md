# Harta e ndikimit të ndryshimeve

Përditësuar: 04.11.2026. Kjo hartë ruan vendet që duhen marrë parasysh kur
ndryshon një funksion i projektit. Shërben si pikënisje për kontroll; varësitë
konfirmohen në kod për ndryshimin konkret.

## Si përdoret nga Codex

1. Përcakto kategorinë dhe objektin e ndryshimit: task, projekt, takim, Note,
   planifikim, realizim ose raport.
2. Ndiq fushën ose sjelljen nga formulari dhe API-ja te listat, paraqitjet,
   gjeneruesit e raporteve dhe eksportet që e përdorin. Lista më poshtë është
   kontroll i ndikimit, jo kërkesë që çdo faqe të ketë të njëjtën paraqitje.
3. Për çdo ndryshim funksional ose vizual, njofto përdoruesin për faqet dhe
   raportet e tjera të prekura pas analizës në kod, para përgjigjes përfundimtare.
   Kjo përfshin ngjyra, CSS, filtra, etiketa dhe printim. Nëse shtrirja në këto
   vende nuk është miratuar tashmë, emërtoji dhe pyet një herë:
   **“Ky ndryshim prek edhe [faqet]. Dëshiron ta zbatojmë edhe atje, apo t'i lëmë
   vetëm për kontroll?”** Mos e hiq pyetjen duke e quajtur ndryshimin “lokal”.
   Përmendja e Common View ose një faqeje tjetër të vetme nuk do të thotë
   automatikisht se vendet e lidhura përjashtohen. Nëse përdoruesi e kufizon
   shprehimisht punën ose e ka miratuar tashmë shtrirjen, respekto vendimin pa
   pyetur përsëri, por prapë trego ndikimin. Nëse nuk ka ndikim tjetër të
   identifikuar, thuaje shkurt pa pyetje shtesë. Përfundo punën e pavarur të
   autorizuar ndërsa pret përgjigjen për pjesën shtesë. Leximi ose përditësimi i
   këtij dokumenti nuk e zëvendëson këtë komunikim me përdoruesin.
4. Për “vetëm kontroll”, verifiko sjelljen dhe raporto mospërputhjet pa bërë
   ndryshime shtesë. Dallo verifikimin në kod nga prova reale në UI/API.
5. Përmbylle me një listë të shkurtër: implementuar, kontrolluar, mbetet për
   kontroll. Mos shëno si të përfunduar një kontroll që nuk është kryer.
6. Kur zbulohet një përdorues i ri i të dhënës ose ndryshon arkitektura,
   përditëso rreshtin përkatës këtu. Excel-i është kopje për kontroll manual;
   dokumenti në repository mban udhëzimin e qëndrueshëm.

Shembull: kur kërkohet ndryshimi i ngjyrës së BLL në Common View, kontrollo
1H SHTYPI Today/Tomorrow dhe raportet që shfaqin BLL. Nëse edhe ato paraqitje
preken, tregoji dhe pyet për shtrirjen. Stilet e veçanta nuk e heqin këtë
detyrim dhe nuk nënkuptojnë se ngjyra përditësohet automatikisht gjithkund.

## Emërtimet e grupuara

- **Department Views**: Development View, Graphic Design View, Product Content
  View. Janë implementime të veçanta; kontrollohen të tria kur preken.
- **My View**: mënyrë shfaqjeje brenda faqeve të departamenteve, krahas
  Department View; nuk është një implementim i vetëm për të gjitha departamentet.
  Development, Graphic Design dhe Product Content ruajnë skedën dhe pamjen në
  adresë. Kontrollo që “My View Dep” të hapë All si nga Meetings në My View,
  ashtu edhe nga pamja Department.
- **Finance View**: implementim më vete. Human Resources aktualisht është
  “Coming soon”; shtoje në hartë kur të implementohet.
- **M1 / M2 / M3**: Morning Report, After Break Report dhe Meetings Report.
  Një kontroll i grupuar përfshin të tre, sipas seksionit dhe të dhënave që përdorin.
- **M1 PIKAT, M2 PIKAT, M3 PIKAT**: rrjedha të veçanta nga raportet e mësipërme.
- **Development → Meetings → M1, FRG/ASC**: My View dhe pamja e departamentit
  lexojnë vetëm në ekran porositë FRG dhe reklamimet ASC nga ora 08:00 e
  ditës pararendëse deri para orës 08:00 të sotme, sipas orës së Berlinit.
  Të hënën intervali nis të premten në 08:00. Fundjava shfaqet në M1 të së
  hënës. API-ja vetëm për lexim kthen statusin e porosive, kategoritë fikse të
  reklamimeve dhe kohën e krijimit me saktësi në minutë. Tabelat FRG dhe ASC
  shfaqin datën dhe orën e krijimit sipas Berlinit. Përgjigjja nuk përmban
  identifikues, klientë apo shuma.
  Në PrimeFlow të dhënat u shfaqen vetëm përdoruesve të Development. Kontrollo
  përgjigjen me të zeza në pikën e M1, tekstin për zero raste të konfirmuara,
  kufirin e datës dhe mesazhin kur të dhënat nuk janë të disponueshme.
  Eksporti Excel i Development përdor gjeneruesin e
  përbashkët të M1 pa këtë shtesë të ekranit. Raportet M1/M2/M3 dhe M1 PIKAT
  përdorin rrjedha të veçanta. Për konfigurim, përdor të njëjtin sekret në
  `PRIMEFLOW_M1_API_KEY` në Fragmento dhe `FRAGMENTO_PRIMEFLOW_M1_API_KEY` në PrimeFlow.
- **FinEx**: aplikacioni i financave lexon stafin, mungesat, vonesat, pushimet, realizimin dhe
  bilancin e pushimit vjetor nga `/api/integrations/finex` (`docs/finex-api.md`).
  Kontrolloje kur ndryshon formati i shënimit në Common View, kategoritë e
  mungesave, llojet e pushimit, llogaritja e pushimit vjetor ose përqindja e
  *Realizimi ditor*. Këto të dhëna do të përdoren për pagat.
- **Projects**: përfshin faqet e projektit të përgjithshëm, Development,
  Product Content dhe Graphic Design, sipas llojit të projektit.
- **Reports** dhe **Exports**: kontrollohen raporti/formati konkret që përdor
  të dhënën, jo automatikisht çdo raport në projekt.

## Lista e kontrolleve sipas kategorisë

Shenja `08:00` e detyrës lexohet nga rreshti i parë jo bosh i titullit.
`EM` njihet si fjalë më vete pavarësisht shkronjave të mëdha ose të vogla.
Kontrollo PX Notes, Common View, My View, raportet M1/M2/M3, 1H SHTYPI
Today/Tomorrow, M3 PIKAT, BZ, Discord dhe eksportet për tituj me disa rreshta.
Ora e afatit dhe rreshtat pas titullit nuk e caktojnë këtë shenjë.

| Ndryshime në… | Ku duhet të kontrollohen |
|---|---|
| Taska - ndryshime të përgjithshme | My View, Department Views, Finance View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, PX Notes, PX JAV, Weekly Planner, Monthly Planner, Open Tasks, Admin Tasks, Projects, Task Details, Realization, Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, Meeting Scheduler, WFC INT, Comments, Reviews, Kontrolli ditor RLZ, Weekly Planning Check |
| Taska - personale / R1 / BLL | My View, Department Views, Finance View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, PX Notes, PX JAV, Weekly Planner, Monthly Planner, Open Tasks, Admin Tasks, Projects, Task Details, Realization, Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT |
| Taska - sistemore / përsëritje | System Tasks, System Tasks Report, My View, Department Views, Finance View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, Weekly Planner, Realization, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, Task Details |
| Taska - nga PX Notes | PX Notes, My View, Department Views, Finance View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, Projects, Weekly Planner, Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, Task Details |
| Mbyllja e detyrave të email-it | Burimi i email-it nga PX Notes dhe shenja EM në rreshtin e parë. Kontrollo Task Details, Open Tasks, Admin Tasks, WFC INT, Department Views me My View, Finance, PX Notes dhe PX JAV (ruajtjen e kopjeve dhe mbylljen në grup), Discord, zërin, GA Assistant dhe MCP. Provo mbylljen dhe rihapjen, komentin bosh ose të përgjithshëm, llogarinë admin dhe statusin që del nga sasia e kryer. Komenti me autor dhe datë ruhet me statusin në historikun e detyrës. Kontrollo kolonën KOMENT në tabelat përkatëse të M1/M2/M3 dhe komentet në 1H Reports në ekran dhe eksport. |
| Taska - nga PX JAV | PX JAV, PX Notes (edhe printimi dhe Excel), My View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, Weekly Planner, Projects, PX JAV Kontrolli, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, Task Details |
| Taska - nga takimet | Meetings, My View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, System Tasks, Weekly Planner, Realization, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, Department Views, Task Details |
| Projekte - ndryshime të përgjithshme | Projects, Department Views, My View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, PX Notes, PX JAV, Weekly Planner, Monthly Planner, Meeting Scheduler, Realization, Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, Task Details, Open Tasks, Weekly Planning Check |
| Projekte - faza / checklista | Projects, Meetings, Common View, Department Views, My View, Exports, Task Details |
| Takime externe | Weekly Planner Short, Common View, My View, Department Views, 1H SHTYPI Today, 1H SHTYPI Tomorrow, Meeting Scheduler, Projects, Admin Tasks, M1 / M2 / M3 |
| Kategoritë e takimeve nga Outlook | Common View, Takimet (lista dhe detaji), Meeting Scheduler, GA Time Table i Admin Tasks, M1 i Development dhe Excel, M1 / M2 / M3, End Week BZ, M3 PIKAT, 1H SHTYPI Today/Tomorrow dhe bashkëngjitja GA e 1H Reports. Kontrollo paletën e ekranit dhe të raporteve, si edhe etiketën `BLLOK` pranë titullit në ekran, printim dhe eksporte. Rregulli përdor emrin e plotë `TAKIM BLLOK` dhe ngjyrën `#B8A3D3` aty ku aplikohet paleta. Takimet PARA/PAS që trashëgojnë paletën e takimit ekstern marrin edhe etiketën. |
| Takime interne | Common View, My View, Department Views, 1H SHTYPI Today, 1H SHTYPI Tomorrow, Meeting Scheduler, Admin Tasks, M1 / M2 / M3 |
| Checklista takimesh | Projects, Meetings, Common View, Department Views, My View, Exports |
| PX Notes | PX Notes, My View, Department Views, Finance View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, Projects, Weekly Planner, Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT |
| Claude → PX Notes dhe detyrat | Sesioni MCP identifikon Claude nga callback-et e klientit të regjistruar në OAuth. Krijimet ruajnë `from_claude` dhe detyrat e krijuara nga PX Notes trashëgojnë burimin. Kontrollo etiketën dhe filtrin Burimi në PX Notes, printimin dhe Excel-in, Task Details, Common View, Development, Graphic Design dhe Product Content (My View dhe kolona TITULLI në Daily Report) dhe Finance. Provo të njëjtën llogari në Claude, në ChatGPT dhe gjatë krijimit manual. |
| Claude → pikat në PX Notes dhe detyrat ekzistuese | `update_ga_note` dhe redaktimi i titullit me `update_task` shënojnë rreshtat e rinj nga sesioni i verifikuar me “Shtuar nga Claude”. `claude_note` vendos të njëjtin prefiks për çdo pikë në rresht më vete. Detyrat e lidhura trashëgojnë pikat nga PX Notes. Historiku i detyrës ruan `source: claude`. Kontrollo PX Notes, Task Details, Common View, Daily Report për Development, Graphic Design, Product Content dhe Finance, 1H dhe M1/M2/M3. Provo një pikë, disa pika, një redaktim manual dhe riprovimin e së njëjtës kërkesë. |
| ASISTENTI DV → Steps dhe kopjet | `add_task_step` shkruan te `checklist-items`. Kontrollo prefiksin në Steps dhe historikun. Për PX Notes provo rinumërimin gjatë shtimit, konvertimin në detyrë dhe shtimin e personave nga Weekly Planner Short. Përmbledhja `/tasks/by-ga-notes/summary` sjell `claude_task_notes` edhe kur shënimi fillestar është manual. Kontrollo filtrin Burimi, printimin dhe Excel-in pa përsëritur pikat dhe pa ndryshuar statusin Lexuar. |
| Etiketat portokalli të Claude | `ClaudeSourceBadge` identifikon krijimin e plotë. Për pikat, numri del i pari dhe `ClaudePointBadge` në fund me titullin “Shtuar nga Claude”. `ClaudePointOffset` ruan pozicionet për Strike / Undo. Provo detyrën e palosur dhe të hapur, Steps në Development dhe te projekti dhe formatimin e veçantë në PX Notes. Kontrollo HTML të raporteve, printimin e Common View dhe Weekly Planner, PNG të Short dhe Excel të PX Notes (✳ në fund). |
| Shenjat në formularët e titullit të detyrës | Short, System Task Instances dhe “Hap detyrën” nga komentet përdorin `TaskEditDialog`. Kontrollo edhe Open Tasks, Waiting Confirmation GA, Admin Tasks, formularët në Projects, krijimin e detyrës nga PX JAV dhe variantet me Strike / Undo në Task Details, Department Views, My View dhe Finance. Provo titullin me disa rreshta, fushën e çaktivizuar për një detyrë nga shënimi dhe ruajtjen e `[[added]]` / `[[done]]` kur ndryshon titulli ose vetëm një fushë tjetër. |
| Claude → Lexuar dhe kuptuar | `claude_confirmations` ruan konfirmimin personal sipas përdoruesit, detyrës ose PX Note dhe versionit. Vetëm përgjegjësit aktivë të detyrës ose të shënimit të pacaktuar ende në detyrë në Weekly Planner Short marrin kërkesë. Për hapat me përgjegjës kontrollo edhe caktimin e hapit. Pa përgjegjës nuk ka kërkesë. Testo dy përgjegjës, një person jashtë detyrës (edhe admin), ricaktimin dhe shtimin e pikave. Kontrollo Notifications (veprimet masive nuk konfirmojnë), PX Notes, filtrat, printimin, Excel dhe My View në Development, Graphic Design, Product Content e Finance. Statusi i përmbledhur në Common View, Short, M1/M2, M1 PIKAT dhe 1H kërkon konfirmimin e të gjithë përgjegjësve aktualë. Diskutimi mbetet i veçantë. |
| PX Notes - inicialet e pikave | Kontrollo `getInitials`, `_px_initials` dhe konfirmimin direkt nga rreshti. Provo 1. RA:, RA/EF:, emra me iniciale identike dhe pika pa iniciale. Vetëm prefiksi i pikës përcakton marrësit brenda ekipit të caktuar. Caktimi i drejtpërdrejtë i një hapi ka përparësi. |
| Konfirmimi në tabelë | Në My View të Development, Graphic Design, Product Content dhe Finance, kontrollo kolonën Lexuar pas titullit, lidhjen me ID të detyrës ose shënimit burimor dhe tikun personal pas rifreskimit. Në PX Notes provo listën e mbyllur “Për konfirmim”, kalimin te rreshti, kthimin te filtrat dhe një detyrë pa shënim. Hapja e pikave nuk konfirmon leximin. Notifications dhe printimi vazhdojnë të përdorin vetëm kërkesat e pakonfirmuara. |
| Daily Report → shënimi i plotë dhe pikat e reja | Në të katër departamentet krahaso `DailyTaskTitleCell` me Edit Note për PX Notes dhe PX JAV. Ruaj rendin, komentet, vijëzimin dhe ikonat. Në My View, PX Notes dhe Notifications provo një pikë të lexuar dhe një të re në të njëjtën detyrë. Vetëm shtesat personale në pritje dallohen me portokalli. Kontrollo numrin e pikave, një tik për grupin, rinumërimin dhe historikun nga versionet e vjetra. |
| Daily Report → hapat e Claude | Në Development, Graphic Design, Product Content dhe Finance provo një hap që gjendet në tekstin e detyrës dhe një hap vetëm te Steps. Ikona në fund ruhet pas konfirmimit dhe rifreskimit. Theksimi tregon vetëm hapat në pritje të konfirmimit. |
| Claude → redaktimi i shënimit të plotë | Në PX Notes dhe detyrat e redaktuara nga Claude provo pika mes rreshtave COM dhe pas trupit të shënimit. Krahaso rendin me Edit Note, My View, Common View dhe Task Details. Provo dërgimin e përsëritur, ruajtjen e komenteve të mëparshme dhe të vijëzimeve. |
| Edit Note → pikat e Claude të ruajtura vetëm te detyrat e lidhura | Editori i PX Notes, dialogu i përbashkët dhe faqja PX JAV marrin `claude_task_notes` nga përmbledhja e detyrave. Provo dy kopje me të njëjtën pikë, Strike, Save, rihapje dhe Undo. Kontrollo që pika të ruhet vetëm një herë në shënim dhe në detyrat e lidhura. Verifiko paraqitjen në My View, Common View, Task Details, 1H dhe M1/M2/M3. |
| PX Notes → Create Task → Title | Provo titullin e ndryshuar në PX Notes dhe nga formulari i njëjtë në M1, 1H Reports, Morning Report, After Break dhe Tomorrow Print. Kontrollo shënimin burimor dhe kopjet në Daily Report pas ruajtjes. Për email provo prefiksin 08:00 dhe ruajtjen e pikave, vijëzimeve dhe lidhjes me emailin. Provo edhe ndryshimin e shënimit nga dikush tjetër ndërsa formulari është i hapur. |
| Daily Report → Edit Note → Save changes | Për PX Notes dhe PX JAV provo shtimin e një pike pa ndryshuar titullin ose datën e detyrës në raport. Kontrollo që `source-note-saved` përditëson menjëherë kopjet e të njëjtit shënim në ekran dhe që përgjigjja e një leximi të nisur para ruajtjes nuk e kthen tekstin e vjetër. |
| Claude → 1H | 1H SHTYPI Sot/Nesër lexon burimin e detyrës nga Common View. 1H Reports shënon detyrat dhe shënimet e padiskutuara që ruajnë burimin Claude. Kontrollo preview, printim dhe eksportet. Tabela e simboleve te M3 End of Day përdor gjeneruesin e SHTYPI Nesër me etiketën e burimit të çaktivizuar. |
| Claude → planifikimi javor | Common View e shfaq burimin në tabelën javore, pamjen ditore, printim dhe Excel. Weekly Planner dhe snapshot-et e reja marrin `from_claude` nga `/planners/weekly-table` dhe e shfaqin në kartela, printim e Excel. Weekly Planner Short mban burimin për çdo detyrë të caktuar dhe shënim të planifikuar, me paraqitje në plan, printim, PNG dhe Excel. Kontrollo të njëjtin titull manual dhe nga Claude, si dhe një detyrë të kthyer nga PX Notes. |
| Claude → M1/M2/M3 | Raportet kryesore përdorin `ReportSectionPreview` dhe shënojnë burimin pranë titullit të detyrës dhe te PX Notes ku raporti i liston. M1/M2/M3 PIKAT kanë të dhëna dhe eksporte të veçanta. Tabet M1/M2/M3 të Development përdorin komponent dhe gjenerues Excel të përbashkët. Kontrollo tabelat, versionet HTML (edhe pamjen e përmbledhur të email-eve të PX Notes) dhe eksportet me detyra manuale, detyra nga Claude dhe detyra të kthyera nga PX Notes. |
| PX JAV | PX JAV, My View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, Weekly Planner, Projects, PX JAV Kontrolli, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT |
| Mungesa dhe pushime | Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow (edhe tabelat hyrëse), 1H Reports, Weekly Planner, PX JAV / PX JAV Kontrolli, Realization / Kontrolli ditor RLZ, Weekly Planning Check, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, End Week BZ, Reports / Daily Report, eksportet e detyrave, raportimi personal Discord 1H/M2/M3. Formulari PV në Common View ruan llojin e pushimit të posaçëm veçmas. Administratori ose menaxheri e miraton aty. Regjistrimet e miratuara pas datës së importit shtohen te kolona përkatëse e stafit dhe te bilanci personal. Bilanci dhe blloku 10-ditor i PV-së përdorin vetëm pushimin vjetor të zakonshëm. Kontrollo etiketat e posaçme te pamjet e Common View, blloqet dhe kopjet e Weekly Planner / Short, paralajmërimet te PX Notes, PX JAV dhe Meeting Scheduler, tabelat e prezencës M1/M2/M3 e 1H SHTYPI, kopjet e Realization, raportin BZ M3 dhe eksportin Excel. Rrjedhat personale të Discord vazhdojnë të përdorin përjashtimet e prezencës. Kontrollo edhe të dhënat e vjetra pa lloj të caktuar. |
| Kërkesat për pushim vjetor | Ekipi → Kërkesat për pushim vjetor. Punonjësi zgjedh llojin me të njëjtat etiketa si në Common View. Kontrollo dërgimin, llojin në historik dhe te miratuesi, njoftimet dhe qasjen te vendimi. Miratuesi caktohet nga departamenti (Development → Laurent Hoxha, Product Content dhe Graphic Design → Diellza Veliu). Miratimi përcjell llojin, datat dhe orët në Common View në të njëjtin transaksion. Kontrollo kolonën përkatëse te Pushimi vjetor i stafit dhe pamjet e rreshtit “Mungesa dhe pushime”. Kërkesat në pritje dhe të refuzuara nuk krijojnë regjistrim në Common View. Kërkesat e vjetra pa lloj trajtohen si pushim vjetor. |
| Bilanci i pushimit vjetor | Ekipi → Pushimi vjetor i stafit. Pamja e stafit, kolonat e raportit dhe importi PX u lejohen administratorëve dhe miratuesve të caktuar. Kontrollo lidhjen emër–llogari, datën e fundit të periudhës, kolonat shtesë dhe kolonën e fundit “Gjendja totale”. Për importet e vjetra, kolonat shtesë plotësohen nga Excel-i kur importohet raporti. Ekipi → Kërkesat për pushim vjetor tregon bilancin personal. Nga dita pas raportit zbriten PV-të e miratuara në Common View, edhe të ardhshmet, pa mbivendosje, fundjava dhe festa PX. Kontrollo edhe ndryshimet manuale të PV dhe FEST, importin e përsëritur dhe kërkesat me orë (8 orë për ditë). Bilancet nuk dërgohen te raportet M1/M3, PX Notes, Weekly Planner Short apo Meeting Scheduler. |
| Rregullat e PV-së | Ekipi → Rregullat e PV-së. Teksti i redaktueshëm dokumenton politikën. Llogaritja përdor datën e punësimit në kartelën e stafit ose datën e importuar nga Excel-i, bilancin e fundit dhe PV-të e Common View. Kontrollo pragun në ditën kur plotësohen gjashtë muaj, shtesën në mbyllje të muajit, korrigjimin në dhjetor, bartjen në janar, afatin prej tri ditësh kalendarike dhe bllokun pa festa e fundjava. Barazimin me orë faktike dhe minuta të kompensuara e regjistron miratuesi te kërkesa e miratuar. Kontrollo që barazimi të pasqyrohet te Pushimi vjetor i stafit dhe bilanci personal, ndërsa orari i miratuar në Common View vazhdon të ushqejë Weekly Planner Short, PX Notes, Meeting Scheduler dhe raportet e prezencës. |
| Eksporti Excel i pushimit vjetor të stafit | Ekipi → Pushimi vjetor i stafit → Eksporto Excel. Eksporti përdor të njëjtin burim dhe të njëjtat të drejta si tabela. Kontrollo renditjen e kolonave, orët e korrigjuara manualisht, datat dhe numrat si qeliza Excel, vlerat që mungojnë dhe formatin nga standardizuesi PX. |
| WFC INT / Waiting Client | WFC INT, My View, Department Views, Finance View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, PX Notes, PX JAV, Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT |
| Planifikim | Weekly Planner, Monthly Planner, PX JAV, My View, Common View, 1H SHTYPI Today, 1H SHTYPI Tomorrow, Realization, Weekly Planning Check, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT |
| Hijezimi i detyrave të përsëritura në Weekly Planner Short | Pas ditës së parë të caktimit, Short përdor gri `#9CA3AF` për tekstin, butonat dhe ikonat e kartës, duke ruajtur ngjyrën e statusit dhe funksionin e kontrolleve. Print, Excel dhe PNG përdorin të njëjtën nuancë për tekstin. Weekly Planner, Common View dhe Admin Tasks kanë stilet e tyre për përsëritjet. |
| Realization dhe Reviews | My View, Department Views, Finance View, Realization, Reviews, Common View, Weekly Planner, Kontrolli ditor RLZ, M3 PIKAT |
| Prania në planifikim | `common_leave.attendance_on` lexon Common View për `get_tomorrow_planning`, `get_m3_control_summary`, M2, M3 dhe 1H SHTYPI Sot/Nesër. Krahaso me M1 dhe tabelën PV të M3 për ditën e parë, të mesme dhe të fundit. Kontrollo orën e ardhjes edhe kur mungon, filtrat sipas personit e departamentit dhe eksportin Excel. |
| M3 Control MCP (lexim) | Mjetet `get_m3_*`, `get_tomorrow_planning` dhe `get_meeting_reconciliation` (`app/services/m3_control.py`) lexojnë rregullat e M3 End of Day, M3 PIKAT, Common View 1H/mungesat, Realizimin ditor, PX Notes, takimet/TAK INT/Mira dhe festat. Kur ndryshon një nga këto rregulla, kontrollo edhe `tests/test_m3_control.py` dhe `PRIMEFLOW_M3_MCP_DOCUMENTATION.md`. Mjetet janë vetëm për lexim dhe nuk ndryshojnë raportet. |
| Regjistrime dhe Mira | Regjistrimet, Mira, Meetings, PX Notes, Task Details |
| Ngarkimi i videos te Regjistrimet | Regjistrimet dhe Detaji i takimit përdorin të njëjtin formular, me takim dhe datë të paraplotësuar nga detaji. MP4/WebM hyjnë në historikun dhe arkivën FILES ekzistuese. Kontrollo riprovimin me të njëjtin ID, ruajtjen e skedarit të plotë, luajtjen, citimet, screenshot-in, shkarkimin, protokollin dhe detyrat. Takimet dhe Historia e klientit shfaqin videon te seanca. Analiza e videos së lidhur përdor datën e seancës për afatet relative. Videot pa audio luhen dhe shkarkohen, kurse analiza dhe zgjedhja për Përmbledhjen e seancës kërkojnë një pistë audio. Kontrollo PX Notes, printimin dhe Task Details pas konfirmimit të detyrës. |
| Regjistrime → Soniox | `SONIOX_API_KEY` aktivizon `stt-async-v6` për transkriptin fillestar dhe ridëgjimin. Kontrollo analizën e re, ripërpunimin, protokollin, citimet me kohë, propozimet e detyrave dhe Generate Session Summary te Takimet. Historia e klientit dhe PX Notes marrin shënimet ose detyrat e lidhura nga këto rrjedha. |
| Regjistrime → Transkripti i korrigjuar | Pas analizës, worker-i ridëgjon audion dhe ruan korrigjimin për secilën pjesë. Regjistrimet shfaqin tekstin e korrigjuar kur të gjitha pjesët janë gati. Kontrollo ripërpunimin nga pronari për regjistrimet e vjetra, riprovimin, origjinalin, kopjimin dhe hapjen e audios nga intervali. Protokolli, citimet dhe propozimet e detyrave vazhdojnë të lexojnë transkriptin origjinal. Takimet, Historia e klientit, PX Notes dhe raportet e lidhura përdorin të dhënat ekzistuese të takimit dhe të detyrave. Mira/Discord kanë transkriptim më vete. |
| Mira Notetaker / Smart Notes | Mira → Notetaker dhe API-ja e historikut shfaqin çdo takim të përpunuar për të gjithë përdoruesit e autentikuar të PrimeFlow, pavarësisht organizatorit ose kanalit të nisjes. Përmbledhja ruhet veç shënimeve dhe transkriptit. Kontrollo Discord (`/takimi`, Mira Zhvillim, `mira-kontrolli`, kanalet personale), Mira → Shënimet, PX Notes, lidhjet e transkriptit dhe përjashtimin ekzistues të Mira Notes nga 1H Reports, After Break Report dhe M1 PIKAT. |
| Nisja e botëve të regjistrimit | Boti kryesor i Discord-it dhe Mira Zhvillim përdorin të njëjtin format të shënimeve. Moduli `discord_voice_note_format.py` ndan etiketat dhe datën nga klienti OpenAI dhe router-at FastAPI. Kontrollo importin e të dy botëve në një proces të pastër dhe gatishmërinë në Discord pas deployment-it. |
| Mira Takime Interne | Detaji i TAK INT dhe MCP përdorin ID-në e takimit dhe datën e seancës. Kontrollo orën e njoftimit në TAK INT para audios, transkriptin e pjesshëm, veprimet me përgjegjës dhe afat, orarin, anulimin, zgjedhjen në mbivendosje, Fillo/Ndalo dhe të drejtat e transkriptit. `ga_agenda` ndan statuset e transkriptit me detajin dhe jep datën/orën për lidhjet TAK EXT. Lidhja manuale TAK INT → TAK EXT ruhet veç lidhjeve të gjeneruara që përdorin Common View, GA Time Table dhe raportet e takimeve. Kontrollo këto pamje dhe M3 PIKAT për regresion, si dhe kufizimin e transkriptit nga katalogu i përgjithshëm i Mira dhe Ask Mira. |
| Ask MIRA | Komanda `/mira pyet`, përmendjet e botit kryesor, API-ja Discord dhe lidhjet te segmentet e Notetaker. Karta private shfaq pyetjen, përgjigjen dhe burimet e lidhura. Transkripti është burimi, kujtesa mban kontekstin dhe qasja verifikohet sërish para kthimit të burimeve. Kontrollo dërgimin privat, identitetin e revokuar, kufirin e pyetjeve, hapjen e lidhjeve dhe komandat e raportimit 1H që ndajnë grupin `/mira`. |
| Mira Notetaker / Kujtesa e takimit | Notetaker dhe Kujtesa shfaqin pikat, sqarimet, burimet dhe historikun për përdoruesit e autentikuar. Çdo përdorues mund të japë sqarim dhe historiku ruan autorin. Projekti lidhet nga një përputhje unike në departamentin e takimit. Kontrollo që një çështje e përsëritur të ruajë burimet edhe kur takimet u nisën nga dy persona dhe që sqarimet të ruhen veç transkriptit. Kontrollo regresionin te raportimi orar, PX Notes dhe dërgimi në Discord. |
| Mira Notetaker / Pamjet e takimit | Pikat e hapura dhe Historiku i takimeve hapen nga shiriti i pamjeve të takimit. Mbyllja nga rreshti përdor statusin dhe versionin e së njëjtës pikë në Kujtesë. Kontrollo listën e pikave të hapura, numrin në katalog, „Për t’u ndjekur“, autorin në Kujtesë dhe rifreskimin pas konfliktit. Historiku çon te takimi i mëparshëm. Lidhjet nga Kujtesa dhe Discord duhet të hapin takimin dhe të theksojnë segmentin burimor kur lidhja përmban ID-në e segmentit. |
| Mira → Takimet | Lista dhe detajet përdorin të njëjtin format të datës dhe orës së takimit. Në detaje, data dhe ora shfaqen pranë titullit. Titulli Discord shkurtohet kur data dhe ora vijnë edhe nga regjistrimi. Katalogu bashkon 1H Host dhe regjistrimin Discord nga `voice_meeting_id` ose nga sloti i regjistrimit automatik. Raportimi i stafit pa Host hapet brenda regjistrimit të po atij sloti kur ka një të tillë. Shënimet e vjetra pa takim të lidhur mbeten të arritshme brenda Takimeve. Kontrollo lidhjet e vjetra Notetaker dhe Shënimet, hapjen e pikave nga Kujtesa, lidhjen e shënimit nga PX Notes, panelet Discord dhe lidhjet e segmentit nga Ask MIRA. Transkripti Desktop kufizohet te pronari. 1H Reports, After Break Report dhe M1 PIKAT përdorin burimet dhe filtrat e tyre ekzistues. |
| Mira → Shënimet dhe transkripti | Pamja e përbashkët grupon segmentet radhazi sipas folësit për Discord dhe Host dhe ruan tekstin origjinal të shënimit. Për Discord, lidhjet e segmentit vazhdojnë të theksojnë fragmentin e saktë brenda bllokut. Kontrollo lidhjet nga Kujtesa dhe Ask MIRA, lidhjet e shënimit nga PX Notes dhe qasjen për transkriptin Desktop, ku regjistrimi nuk dallon folësit. Seksioni i përgjithshëm i takimit lidh detyrat dhe shënimet e krijuara nga Host ose nga diktimi Discord; Discord ruan ID-të me krijimin në të njëjtin transaksion. Kontrollo Task Details, PX Notes dhe riprovimin pa kopje. |
| Mira Zhvillim → Komente për detyrat | Regjistruesi Discord `ai_agent` përgatit komentet pas përfundimit dhe `Analizo transkriptin` mbulon regjistrimet e mëparshme ose riprovimin. Ruajtja automatike kërkon titull të saktë në dëshmi, një detyrë të vetme të folësit të lidhur dhe regjistrim të plotë. Rastet e tjera kërkojnë zgjedhje. Burimi lidhet me segmentin. Task Details shfaq historikun. Daily Report i Development (ekran edhe printim), Realization ditor/javor dhe Excel-i ditor lexojnë komentet sipas datës së takimit. Kontrollo zgjedhjen mes kopjeve, autorizimin, ruajtjen pa kopje, komentet manuale të RLZ dhe migrimin 0224. |
| Mira → Udhëzimet | Adminët dhe menaxherët ndryshojnë udhëzimet e Mira-s pa kod (`mira_prompt_versions`, `app/services/mira_prompts.py`). Versioni më i ri për çdo pjesë përdoret brenda 30 sekondash; pa version, ose kur tabela nuk lexohet, Mira përdor tekstin e kodit. Prek: shënimet e plota dhe përmbledhjet e takimeve (Takimet, PX Notes të takimit, Discord), Kujtesën dhe pikat e takimit (BZ i shënimeve, treguesit te Takimet), Propozimet/komentet e detyrave (Task Details, raportimi 1H, M2/M3 Pikat), shënimet e radhës te Mira Host 1H, Pyet Mira-n, përputhjen e BZ i shënimeve dhe transkriptimin (Discord, Regjistrimet, diktimi te `/speech`). Kur ndryshon një konstante promptesh në kod, kontrollo që `ENTRIES` dhe testet `test_mira_prompts.py` ende e japin tekstin e njëjtë kur s'ka version të ruajtur. | Provo një rregull te "Provo", ruaje, kontrollo takimin e radhës dhe historikun; kthe te origjinali. |
| Mira → BZ i shënimeve | Tabi lexon pikat për t'u ndjekur të Kujtesës nga takimet Discord të ditës (`mira_memory_items/events`) dhe shfaq takimin burim me ngjyrat e Takimeve. Statusi ruhet në `mira_note_placements` (migrimi 0243). Pika quhet e vendosur kur Mira gjen detyrë, koment detyre ose PX Note të shkruar pas takimit (job-i `process-mira-note-ledger` çdo 5 minuta, vetëm me `MIRA_MEMORY_ENABLED` dhe `MIRA_NOTE_LEDGER_AUTO_MATCH`), kur komenti i propozuar nga Mira Zhvillim për të njëjtin segment është aprovuar, kur takimi e mbyll pikën, ose kur dikush klikon „Është vendosur“. Vetëm vendosja manuale kthehet. Kontrollo Kujtesën (statusi OPEN/CLOSED/WRONG), propozimet e komenteve, PX Notes (shënimet e takimit të Mira-s përjashtohen si kandidatë), Task Details dhe numrin e pikave të hapura te Takimet, që mbetet i Kujtesës. M3 ende nuk e lexon këtë tab. |
| Mira → Treguesit në listën e takimeve | Numrat pranë titullit numërojnë detyrat dhe shënimet ende të disponueshme, të lidhura me Host ose diktimin Discord. Kur Host dhe regjistrimi hapen bashkë, numrat shfaqen te rreshti i përbashkët. Mira Zhvillim përdor avatarin jeshil të Discord-it në listë. Kontrollo që numrat të përputhen me seksionin “Detyra dhe shënime nga takimi”. |
| Profili i Mira Javor Short | Rreshti i takimit PX JAV SHORT në Mira → Takimet përdor ngjyrën qelibar dhe avatarin me kalendar sipas regjistruesit `px_jav_short`. I njëjti avatar përdoret për profilin e botit në Discord. Kontrollo takimet ekzistuese dhe titujt e redaktuar, ngjyrat në Light/Dark dhe lidhjen nga Weekly Planner Short te transkripti. |
| Titulli i redaktueshëm te Mira → Takimet | Admin dhe Manager mund të redaktojnë titullin e regjistrimeve Discord. Titulli shfaqet në listë dhe detaje dhe përfshihet në kërkim. Kategoria dhe bashkimi me Host përdorin të dhënat e regjistrimit. Kontrollo lidhjet nga PX Notes dhe Kujtesa, titullin e regjistrimit në Discord dhe tekstin e ruajtur të shënimeve. |
| Mira Notetaker / Diktimi i detyrës | “Mira, detyrë për [inicialet] … fund detyre” nga një folës i lidhur në Discord krijon një detyrë 1H pa slot të paracaktuar në kanalin 1H ose Mira Zhvillim dhe e cakton vetëm kur përputhet një punonjës aktiv. Verifiko My View, pamjen e departamentit, Open Tasks, Task Details, njoftimin e caktimit, filtrin e raportimit 1H dhe riprovimin pa kopje. |
| Mira Zhvillim / hyrja automatike | Discord Mira Zhvillim (orari, prania, regjistrimi), mira-kontrolli (paneli Mira Zhvillim), Mira / shënimet, PX Notes (shikimi dhe ruajtja). Orari dhe request_id `autoai-` janë të veçantë nga regjistruesi 1H (`auto1h-`) dhe Mira Host. Finalizuesi i përbashkët ruan automatikisht shënimet e `auto1h-` dhe të `autoai-` me recorder `ai_agent`; nisjet manuale mbeten me ruajtje manuale. Kontrollo deduplikimin, lidhjen me transkriptin, statusin Ruajtur dhe kthimin te ruajtja manuale pas dështimit. |
| Transkriptimi i takimeve → Soniox | Çelësi i backend-it aktivizon `stt-async-v6` te Mira 1H, Mira Zhvillim, `/takimi`, Mira Javor Short, Mira Takime Interne dhe Mira Desktop. Kontrollo rendin, folësit kur identifikohen, citimet dhe kalimin te OpenAI kur Soniox dështon. Verifiko lidhjet te Mira → Takimet dhe Shënimet, Weekly Planner Short, TAK INT dhe PX Notes, përfshirë qasjen e pronarit në transkriptet Desktop. |
| Mira / rilidhja me Discord Gateway | Mira 1H, Mira Zhvillim, Mira Javor Short dhe Mira Takime Interne presin deri në 15 sekonda. Regjistrimi vazhdon kur lidhja rikthehet, boti është në të njëjtin kanal zanor dhe procesi i audios vazhdon. Mira Host 1H përdor lidhje të veçantë, me të njëjtin afat për të rimarrë seancën Discord dhe me rikthim në kanalin e takimit kur duhet një seancë e re. Kontrollo logjet sipas ID-së së takimit, `mira-kontrolli`, Mira → Takimet, PX Notes, transkriptin e Weekly Planner Short dhe të Takimeve Interne, raportet 1H dhe propozimet e komenteve kur audioja është e pjesshme. |
| Emri i takimeve ZHVILLIM dhe botit Mira Zhvillim | Mira → Takimet (filtri ZHVILLIM, lista, kërkimi, detajet dhe historiku), Discord (emri i botit, paneli, komandat dhe ftesat), PX Notes dhe printimi, Task Details, Common View, My View, Development, Graphic Design, Product Content, Finance dhe eksportet Excel që lexojnë burimin e diktimit. Kontrollo titujt e vjetër dhe shënimet e ruajtura me emrin e mëparshëm. |
| Protokolli i takimeve | Sidebar, lista, detaji i seancës, faqja e përbashkët, Historia e klientit, Regjistrimet (Shënim / Injoro / screenshot), PX Notes (Dërgo / Bashko në PX), Meeting Scheduler, Mira → Shënimet private. Konektori MCP i ChatGPT/Claude ruan pikën me API-në manuale të seancës dhe me llogarinë e përdoruesit. Kontrollo takimet me tituj identikë, datën e seancës, numrin e pikave të hapura dhe shfaqjen në faqen e përbashkët e në Historinë e klientit. |
| Takimet externe → Session Summary | Regjistrimet përdorin datën e seancës së zgjedhur, me datën lokale të nisjes për regjistrimet e vjetra. Kontrollo nisjen nga seanca, rilidhjen nga Regjistrimet, historinë e klientit, shënimet/screenshot-et nga regjistrimi, faqen e zgjedhur të seancës dhe citimet që hapin audion. Përmbledhja lexon transkriptin origjinal. Në detajin e TAK EXT, përmbledhja dhe BZ ME ndajnë panelin e seancës. Kontrollo ndërrimin Shqip/English, riprovimin e përkthimit, ruajtjen e citimeve dhe përdorimin e të njëjtit version shqip në emailin e Asistentit GA. Veprimi në Answer përdor redaktimin ekzistues të shënimeve me kontroll të versionit. Verifiko historikun dhe çfarë dërgohet te PX Notes. |
| Takimet externe → Detyrat nga pikat e tabelës | Rreshtat Question / Case përdorin krijimin ekzistues të detyrës dhe ruajnë lidhjen me pikën dhe seancën. BZ ME llogarit shpërndarjen nga pikat e tabelës, shënimet e trajtuara pa detyrë dhe përgjegjësit aktualë, duke përfshirë detyrat ekzistuese nga PX Notes. Kontrollo rihapjen, riprovimin pa kopje dhe shfaqjen në Task Details, My View, Common View, Department Views dhe raportet e lidhura sipas caktimit dhe planifikimit. Përmbledhja e verifikuar përkthehet në shqip për emailin dhe bashkëngjitjen e Asistentit GA për 1H. |
| Takimet externe → BZ ME (Takim) | Detaji i TAK EXT ruan përgjigjet, komentet dhe historikun sipas datës së seancës. Kontrollo qasjen e pjesëmarrësve dhe të stafit të punës kur lista e pjesëmarrësve në PrimeFlow është bosh, seancat e përsëritura, detyrat nga shënimet e seancës dhe riprovimin pas redaktimit paralel. Orari merr TAK INT PAS kur ka lidhje dhe përdor orarin ekzistues të 1H si alternativë. Asistenti GA për 1H përfshin kontrollin e konfirmuar në email dhe në bashkëngjitje. Kontrollo dërgimin manual pas slotit ose pasi raporti është gjeneruar, ruajtjen e përmbajtjes gjatë riprovimit dhe parandalimin e dërgimit të dyfishtë. Common View, GA Time Table, 1H Reports, SHTYPI dhe M1/M2/M3 përdorin takimet dhe detyrat e tyre ekzistuese. |
| Mira Host / takimet 1H | Mira (nisje/ndalim/status), Discord 1H (hyrja, prania, radha, audioja), PX Notes, Common View, 1H SHTYPI Today, 1H Reports (Done dhe strike), Task Details |
| Mira Host → Soniox live | Discord Host mund të dërgojë tekstin e finalizuar nga `stt-rt-v6` te OpenAI Realtime. Kontrollo ndarjen e folësit sipas Discord, pritjen dhe vazhdimin me zë, konfirmimet e propozimeve, lidhjet te Takimet dhe Mira → Shënimet, PX Notes, Task Details dhe raportet që lexojnë detyrat e takimit. Provo kthimin te OpenAI nëse Soniox refuzon lidhjen. |
| Raporte / email / eksporte | Reports, 1H SHTYPI Today, 1H SHTYPI Tomorrow, 1H Reports, M1 / M2 / M3, M1 PIKAT, M2 PIKAT, M3 PIKAT, PX JAV Kontrolli, Weekly Planning Check, Kontrolli ditor RLZ, Print Preview, Print, Email, Exports, History |
| Përdorues dhe përgjegjës | Users, My View, Department Views, Finance View, Projects, PX Notes, PX JAV, Common View, Weekly Planner, Monthly Planner, Meeting Scheduler, Reports |
| Filtri “All users” i departamentit | Development, Graphic Design dhe Product Content ndajnë zgjedhësin me disa persona te All dhe Internal Notes. Kontrollo detyrat me përgjegjës të përbashkët, taskat ndërmjet departamenteve, Print dhe përzgjedhjen e përdoruesve te Excel-i ditor. Një person hap Daily Report personal. My View përdor përdoruesin e kyçur, ndërsa Finance ka filtër më vete. |
| Renditja e departamenteve | Menyja Departments, Weekly Planner, Weekly Planner Short, Monthly Planner, Common View, Admin Tasks, Realization, filtrat që lexojnë `/departments`, përzgjedhësit e takimeve/projekteve te regjistrimet, Weekly Planning Check dhe Excel, 1H SHTYPI Today/Tomorrow, M1/M2/M3 |
| GA PERSONAL - grupet dhe filtrat | Pamja ditore dhe javore e GA PERSONAL, filtri i grupeve dhe etiketat e tabelave; klasifikimi i eventeve ndahet përmes `frontend/src/lib/ga-personal-week.ts`, përfshirë eventet e vjetra të volejbollit. Të dhënat e modulit mbeten të ndara nga detyrat dhe raportet e kompanisë. |

## Varësi që nuk duhen harruar

- Hyrja në PrimeFlow ndahet nga PX Notes Quick dhe `/oauth/consent` për MCP.
  Kur ndryshon sesioni, kontrollo rikthimin pas rinisjes së shfletuesit,
  njoftimet në WebSocket dhe hapjen e lidhjeve drejt GA PERSONAL. Identitetet
  e pajisjeve GA PERSONAL, integrimet në Discord dhe tokenët e konektorëve
  kanë rrjedha të veçanta. Kontrollo gjithashtu gjeneruesin 1H SHTYPI që
  mund të hyjë automatikisht me `/api/auth/login`.
- Kur llogaria pilot përdor kod me email, kontrollo hyrjen, dërgimin SMTP,
  verifikimin njëpërdorimësh dhe rifreskimin e sesionit. Adresa e regjistruar
  duhet të përputhet me AUTH_EMAIL_CODE_ACCOUNT.
- Me AUTH_EMAIL_CODE_ALL=true, hyrjet e reja të stafit kërkojnë kod në emailin e llogarisë. Kontrollo edhe kutinë dërguese, passkey të GA-së dhe hyrjen automatike të MCP e 1H SHTYPI.
- 2FA aktivizohet fillimisht në `AUTH_MFA_MODE=pilot`, me çelësin Fernet
  `AUTH_MFA_ENCRYPTION_KEY` dhe `FRONTEND_URL` të domenit HTTPS ku hapet hyrja.
  Pas verifikimit të identitetit, operatori krijon kodin njëpërdorimësh me
  `python -m scripts.manage_auth_factor EMAIL` nga dosja `backend`. Për
  rikuperim, `--reset` heq faktorët e vjetër dhe revokon sesionet. Kodi jepet
  privatisht, skadon pas 24 orësh dhe përdoret bashkë me fjalëkalimin.
  Testo 2FA për një llogari stafi dhe regjistrimin Hyr me passkey për GA-në
  kryesore në pajisjen e saj. Kontrollo që 1H SHTYPI dhe MCP përdorin
  kredencialet e shërbimit para se të kalosh në `AUTH_MFA_MODE=required`.
  Kontrollo daljen manuale, skadimin 7-ditor për TOTP dhe 30-ditor për passkey,
  dhe rikthimin e sesionit kur API-ja rifillon.
- Llogaritë alias të GA-së (`GA_ALIAS_EMAILS`, p.sh. „Gane new“) dalin nga
  `User.work_staff_filter()`: 1H, M1/M2/M3, PIKAT, Weekly Planner, Common View,
  listat e caktimit dhe eksportet nuk i shfaqin si person më vete. Detyrat e
  tyre mbeten të dukshme sepse `Task.work_staff_filter()` përdor
  `User.company_account_filter()`. Discord-i i tyre numërohet si GA te
  `ga_discord_ids`: përmendjet, `ga_replied`, `ga_reacted`, `reviewed_by` dhe
  tabela Discord e 1H (shfaqet si GA). Kontrollo të gjitha këto kur ndryshon
  identiteti i GA-së ose filtri i stafit.

- `ga_discord_sent` lexon tabelën `ga_discord_sent_messages` (migrimi 0259). Boti
  i mbush mesazhet e çdo llogarie te `ga_discord_ids`, përveç kanalit privat
  `GA_DISCORD_POST_CHANNEL_ID`. Përgjigjet vijnë nga `ga_discord_mentions`
  (arsyeja `reply`), nga arkivi i kanalit të stafit dhe nga mesazhet e vetë
  GA-së. Kur ndryshon kapja e botit, kontrollo të tre burimet.

- Grupi privat RLZ i ASISTENTI GA përdor `ga_discord_rlz` me OAuth të GA-së.
  Kontrollo refuzimin edhe për administratorët e tjerë, lejet e botit në kanalin
  e konfiguruar, faqëzimin, përgjigjet dhe reagimet nga të dyja llogaritë Discord të GA-së.
  Kanali përjashtohet nga arkivat e përbashkëta, përmendjet, agjenda dhe raportet.

- Bllokimi i një adrese te shërbimi i përbashkët SMTP zbatohet në To, Cc dhe
  Bcc për 1H Reports, 1H SHTYPI Sot/Nesër, Kontrolli ditor RLZ, Weekly Planning
  Check, raportet M1/M2/M3 dhe PIKAT, End Week BZ dhe PX JAV Kontrolli.
  Kontrollo listat e ruajtura dhe parazgjedhjet, dërgimet manuale e automatike
  dhe riprovimin e raporteve të ruajtura. Verifiko që dërgimi pa asnjë adresë
  të lejuar ndalet para lidhjes SMTP.

- Në Daily Report të Development, Graphic Design dhe Product Content,
  kolona T/Y/O shfaq Start dhe Due njëra poshtë tjetrës. Klikimi mbi secilën
  hap të dyja datat në të njëjtin dialog. Editori dërgon fushat e ndryshuara
  në një kërkesë të vetme `PATCH /tasks/{id}` dhe përdor dialogun e arsyetimit
  për shtyrje. Kontrollo anulimin, rendin e datave, ruajtjen e njërës ose
  të dyjave dhe rifreskimin e Daily Report. Finance ka kolona të veçanta
  dhe printimi e eksporti i Daily Report kanë formatimin e tyre. Common
  View, planifikuesit, Realization, PX Notes/PX JAV dhe raportet 1H e M1/M2/M3
  lexojnë datat e ruajtura përmes rrjedhave ekzistuese.

- Etiketa e kuqe DL pranë butonit të hapjes së titullit në Daily Report
  të Development, Graphic Design dhe Product Content
  vendos ose heq `is_deadline_important` te `PATCH /tasks/{id}`.
  Në My View, pamjen e departamentit dhe printimin e Daily Report të këtyre
  tri departamenteve, rreshti ka sfond të kuq të lehtë sa kohë mban DL.
  Data e afatit të zgjedhur shton konturin e kuq. Kolona STATUSI ruan ngjyrën
  e statusit dhe pauza ruan sfondin gri. Kontrollo shenjën, titullin, sfondin
  dhe T/Y/O pas rifreskimit. Common View,
  planifikuesit, Realization, 1H SHTYPI Today/Tomorrow, 1H Reports, M1/M2/M3
  dhe eksportet lexojnë vlerën e ruajtur sipas rregullave të veta.

- Në My View dhe pamjen e departamentit për Development, Graphic Design
  dhe Product Content, rreshtat SYS shfaqin Start dhe Due si tekst dhe
  nuk shfaqin butonin DL. Kontrollo opsionet në rreshtat PRJK dhe FT.
  Finance ka kolona të veçanta me data si tekst. Daily Report dhe Excel-i
  ditor identifikojnë paraqitjet SYS sipas `origin_run_at`. Weekly Planner
  lexon edhe datën Due për vendosjen në tabelë.

- Filtri i përbashkët i raporteve M1/M2/M3 përjashton nga tabelat e detyrave
  personat me mungesë gjithëditore. Tabelat MUNGESA dhe VONESA të M1, si edhe
  tabela PV, ruajnë listën e plotë. Kontrollo mungesat gjithëditore dhe të
  pjesshme në pamje, preview dhe email. Kur një raport i ruajtur nuk e ka
  rreshtin e mungesës, rigjenerimi e merr përsëri nga Common Entries.

- Në tabelat automatike të detyrave të M1 Start of Day, M2 Post-Break dhe
  M3 End of Day, kolona TITULLI merr vetëm rreshtin e zgjedhur si titull
  dhe ruan vijëzimin brenda tij. Kontrollo edhe tabelat e ripërdorura në
  M1 PIKAT dhe M2 PIKAT, pamjen paraprake, emailin dhe eksportet pas
  rigjenerimit të raportit.

- **M1 / DET 08:00/DL AM/DUE SOT** përdor përzgjedhjen e M2 Post-Break:
  detyrat 08:00 dhe Deadline Important AM nga fillimi deri te afati, si
  dhe detyrat e hapura AM/AM-PM me afat sot. Detyrat SYS që plotësojnë
  kushtet e tabelës përfshihen në M1, M2 Post-Break dhe M2 PIKAT PËR RAP,
  edhe kur rreshtat SYS janë tashmë në një raport të ruajtur M2 PIKAT.
  Rrjedha e pyetjeve Discord M2 përdor të njëjtën përzgjedhje si më parë.
  Kontrollo tabelën automatike,
  statusin, afatin dhe komentet në ekran, preview, email dhe eksport.
  Filtri DUE DATE ofron Të gjitha, Sot dhe Datat e tjera. Rreshtat 08:00
  marrin ngjyrën e statusit dhe ruajnë kornizën e kuqe. Në ekran, preview,
  email dhe eksport, vetëm qelizat DUE DATE me vlerën SOT marrin sfond të kuq.
  Në tabelat e afateve të M1 dhe M2 Post-Break, kontrolli −/+ në skajin e
  djathtë fsheh të gjitha të dhënat e detyrës dhe lë vetëm + për ta rihapur.
  `ReportSectionPreview` e aktivizon këtë sjellje vetëm për këto dy tabela.
  Në M1 dhe M2 Post-Break, brenda grupeve 08:00 dhe DEADLINE, afatet SOT
  renditen para datave të tjera. Rreshtat DEADLINE / 08:00 janë në grupin 08:00.
  Në tabelat e progresit të M1 dhe M2 Post-Break, detyrat DONE dalin pas
  detyrave të tjera në ekran dhe në daljet e raportit. Renditja sipas
  prioritetit dhe afatit zbatohet brenda secilit grup.
  Në tabelat e progresit të M1 dhe M2 Post-Break, rreshtat DEADLINE dhe
  DEADLINE / 08:00 janë të gjelbër kur progresi është DONE dhe të kuq kur
  detyra është ende e hapur. Kjo zbatohet në ekran, preview, email, Word
  dhe PNG. Etiketa 08:00 ruan kornizën e kuqe, qeliza SOT ruan të kuqen
  dhe pauza ruan ngjyrën gri.
  M1 ruan përgjigjen manuale te **A KA RIORGANIZIM?** gjatë rigjenerimit.
  Në 1H Reports shfaqen detyrat e slotit të zgjedhur dhe detyrat e tjera
  me strike, kalim statusi ose përfundim brenda intervalit të atij sloti.
  Kartat te AKTIVITET NGA SLOTET E TJERA shfaqin slotin e planifikuar
  sipas Common View ose Pa slot në preview, email dhe Word/PNG/Text.
  Kalimet e statusit lexohen nga `audit_logs` dhe strike-t nga
  `task_strike_events`. Tabelat 08:00 dhe Deadline Important AM shfaqin
  në çdo slot detyrat e hapura nga fillimi deri në DONE, edhe pas afatit,
  pa kërkuar slot të caktuar apo aktivitet. Numëruesit e ditës vazhdojnë nga 08:00 deri në
  fundin e intervalit. Kontrollo preview, email dhe eksportet, përfshirë
  tabelën SHTYPI të integruar në raportin 1H të GA-së. SHTYPI Sot/Nesër
  më vete, Common View dhe Mira Host kanë përzgjedhjen e tyre.
  Kur hapet kartela 1H, Discord kërkon sqarim për 08:00 dhe DL AM vetëm
  në datën e afatit.
  Pyet pse nuk është punuar kur statusi është TODO dhe pse nuk është kryer
  kur detyra mbetet e hapur në datën e afatit. Raportet e rifreskuara i
  lexojnë përgjigjet e ruajtura sipas datës, slotit, punonjësit dhe detyrës.
  Në Mira Host dhe Discord, detyrat 08:00 me afat sot që mbeten të hapura
  barten edhe në 11:50. Të dy grupet barten në slotet e pasdites deri në DONE.
  Discord ndjek të dy grupet në 14:20 dhe 16:00 me një pyetje për detyrë
  edhe kur e njëjta detyrë ka të dyja etiketat. Në kartën personale 1H,
  pyetjet 08:00 dhe Deadline AM shfaqen në një bllok të theksuar me titull
  dhe shenjë të kuqe, edhe pas rifreskimit të kartës. Raporti i rifreskuar shfaq
  vetëm përgjigjet e slotit përkatës. Orari 14:10 dhe 14:20 ndan kartën
  Discord të 14:20. Radha e Mira Host përdor detyrat e bartura.
  Tabelat 1H të progresit kanë kolona të ngushta NR, KUSH, DEP dhe STATUS.
  DET 08:00 dhe DET DL AM dalin para pjesës tjetër të detyrave të raportit,
  edhe para tabelës SHTYPI të integruar për GA. NR, KUSH dhe DEP marrin
  ngjyrën e statusit në preview, email, Word dhe PNG.
  DUE DATE shfaq datën e afatit të detyrës para TITULLI në të dyja tabelat,
  në preview, email dhe eksportet Word/PNG/Text, përfshirë detyrat e bartura.
  Kur afati përputhet me datën e raportit, qeliza shfaq SOT me sfond të kuq.
  Eksporti Text shfaq etiketën SOT.
  Në secilën tabelë të 1H Reports, detyrat me afat SOT shfaqen në krye në
  preview, email dhe eksportet e reja. Brenda grupit SOT dhe grupit të
  datave të tjera ruhet rendi i punonjësve dhe i detyrave.
  KOMENT shfaq përgjigjet e ruajtura nga Discord për të njëjtën detyrë,
  datë dhe slot, përfshirë përgjigjet e kartave të zakonshme 1H. Butoni
  Simbolet shfaqet në kolonën TITULLI të preview-t.
  Mira Host lexon detyrat shtesë
  në slotin përkatës. Emaili ruan gjendjen e momentit të dërgimit.

- Pas NOTA PA DISKUTUARA në 1H Reports, tabela Discord lexon komentet dhe përgjigjet nga
  arkivi `ga_discord_channel_messages` për `#det-nga-stafi-per-ga` dhe temat
  publike të kanalit. Instancat pa konfigurimin e serverit Discord lexojnë
  arkivin sipas ID-së unike të kanalit. Përdor zonën dhe intervalet e raportit 1H. Raporti
  10:00 përfshin 08:00 dhe 10:00, ndërsa slotet e tjera përjashtojnë kufirin
  e fillimit dhe përfshijnë fundin. Kontrollo preview, emailin e GA-së dhe
  të marrësve të tjerë, eksportet Word/PNG/Text dhe raportet e ruajtura.
  Pamja Vetëm Notes dhe raportet M1/M2 përdorin seksionet e tyre.
  Kolonat ORA, AUTORI dhe LLOJI kanë gjerësi të kufizuar në HTML/Word/PNG.
  Në pamjen HTML dhe në email, kolonat e Discord përshtaten me gjerësinë e
  raportit. Kontrollo mbështjelljen e përgjigjeve dhe emrave të gjatë të
  skedarëve, si dhe leximin pa lëvizje horizontale në një pamje të ngushtë.
  Për GA kontrollo edhe legjendën e 1H SHTYPI Today të integruar në raport.
  Në preview raporti përdor gjerësinë e panelit, që TITULLI te DET 08:00 të
  marrë hapësirën e lirë. Kufiri i gjerësisë për tabelën Discord zbatohet
  brenda preview-t; emaili dhe eksportet përdorin përmasat e tyre.
  Autorët dhe personat të cilëve u përgjigjen shfaqen me iniciale, duke
  përdorur emrin në PrimeFlow kur llogaria Discord është e lidhur.
  Te një përgjigje, ORA dhe AUTORI i përkasin origjinalit, MESAZHI përmban
  tekstin dhe emrat e skedarëve të origjinalit, ndërsa REPLY NGA përmban
  inicialet, orën dhe tekstin e përgjigjes në të njëjtin rresht. Lidhjet e
  bashkëngjitjeve të komenteve shfaqen te MESAZHI, ndërsa ato të përgjigjeve
  te REPLY NGA. Intervali zbatohet
  mbi orën e përgjigjes; origjinali mund të jetë më i hershëm dhe shfaq edhe
  datën kur është i një dite tjetër. Raportet e ruajtura me katër kolona hapen
  me formatin e tyre edhe kur shkarkohen përsëri.
  Kontrollo kontekstin në preview, email dhe eksporte të reja. Shkarkimet
  nga historiku përdorin përmbajtjen e snapshot-it të ruajtur.
  Përmendjet brenda mesazheve shfaqen me iniciale ose si @përdorues Discord
  kur llogaria nuk identifikohet.
  Hap skedarin në preview përdor pamjen e bashkëngjitjeve të M1/M2.
  API-ja 1H kontrollon kanalin, datën dhe slotin para se të rifreskojë
  lidhjet nga Discord. Emaili HTML lidhet me mesazhin në Discord.

- 1H SHTYPI Today/Tomorrow dhe 1H Reports lexojnë Common View nga databaza
  brenda procesit të autorizuar. Kontrollo preview, printimin nga Common
  View, gjenerimin e raporteve, javët e njëpasnjëshme dhe arkivin e Today
  në 16:00 (të premten 15:50). Kur arkivi mungon, printimi shfaq gabimin e API-së.

- Common View dhe 1H SHTYPI Today/Tomorrow përdorin `waitingConfirmation`
  për rreshtin WFC INT në ekran, printim dhe eksport. WFC INT ka ngjyrë
  mente, WFE të artë dhe detyrat personale vjollcë. Kontrollo legjendat, badge-in CON:,
  pamjet e departamenteve, PX Notes/PX JAV, planifikimin dhe M1/M2/M3. Kontrollo
  inicialet nga Confirm by, detyrat pa konfirmues, filtrin për person dhe
  javën e plotë. Në Common View jashtë mënyrës Short, rreshti mbetet i dukshëm
  me filtrin All ose WFC INT kur rezultati është bosh. Waiting Client dhe
  rreshtat e personalëve për KA/GENT vazhdojnë të përdorin klasifikimet e tyre.

- Development → Meetings → M1 dhe seksioni M1 Zhvillim në Export Excel përdorin
  të njëjtin raport ditor. Pyetja «A KA RIORGANIZIM?» përdor formularin e
  M1 Start of Day në Department dhe My View, me përgjigje të ruajtura më vete
  sipas datës së Zhvillimit. Plani shfaqet gjithmonë në formularin e Zhvillimit.
  Shkaktari i mungesës/vonesës shfaqet në Excel-in e takimeve të brendshme,
  dhe vlerat e ruajtura mbarten gjatë redaktimit të fushave të tjera.
  Formulari shfaqet ndërsa raporti ngarkohet dhe redaktimi aktivizohet pasi
  të jenë ngarkuar përgjigjja dhe lejet e ditës.
  Kontrollo ruajtjen, rifreskimin, ndërrimin e ditës dhe eksportin e M1.
  M2 ka formularin e njëjtë me përgjigjen e vet sipas datës. Të dy formularët
  lexohen nga API-ja e riorganizimit veç përgjigjeve automatike të checklistës.
  Arsyet automatike në Department, My View dhe Excel filtrohen sipas
  departamentit të personit që i regjistroi. Export Excel merr përgjigjen
  e secilit slot veçmas. Kontrollo ndërrimin
  M1/M2 në Department dhe My View dhe që M3 ruan pikat e tij.
  Mungesat, vonesat, pushimet dhe takimet lexohen nga
  Common View. Takimet externe të ditës përfshijnë të gjitha departamentet.
  Pika “Takimet interne” lexon takimet e ditës nga të gjitha departamentet.
  M1, M2 dhe M3 e shfaqin checklistën në gjithë gjerësinë; tabelat e takimeve
  dhe paneli Microsoft Calendar shfaqen te Testimi i Agent.
  Në hyrje te Meetings në Development, ora e PrimeFlow zgjedh M1 para 11:00,
  M2 nga 11:00 deri para 14:00 dhe M3 nga 14:00 deri para 18:00. Pas 18:00
  ruhet skeda e zgjedhur dhe brenda Meetings zgjedhja manuale mbetet aktive.
  Kartat e takimeve në M1 përdorin të njëjtin renderim në Department dhe My View
  të Development. Kartat marrin ngjyrat, orën dhe shenjat CAL/MANUAL/PARA/PAS
  nga të dhënat dhe stilet e Common View. Takimet e anuluara kanë titull të
  vijëzuar me të kuqe. Excel përdor etiketat e plota dhe paletën e raporteve.
  Në ekran, kartat e takimeve vendosen krah për krah dhe rreshti lëviz
  horizontalisht kur kartat nuk zënë vend. Takimet e anuluara dalin në fund
  të rreshtit, sipas renditjes së Common View ditore.
  Në Development → Meetings → M1, Department dhe My View kanë një zgjedhës
  pranë orës për takimet interne dhe externe, me vlerat bosh, “Mbajtur” dhe
  “Anuluar”, si në Common View. Statusi ruhet për datën e kartës përmes API-së
  që përdor edhe Common View. Në printim, statusi shfaqet si etiketë.
  Kur statusi ruhet në Common View, kontrollo edhe raportin e hapur M1/M2/M3
  të Zhvillimit në një skedë tjetër. Në My View dhe Department kontrollohen vetëm
  statuset e datës kur skeda bëhet aktive dhe çdo minutë gjatë shfaqjes. Nëse
  versioni përputhet, serveri kthen 204 pa rindërtuar raportin.
  M1 dhe M3 kanë karta takimesh. M2 rifreskon seksionet e veta ekzistuese.
  Dialogu i anulimit tregon efektin te taskat e gjeneruara dhe takimet interne
  të lidhura. Statusi lexohet edhe në Excel, Common View, Admin Tasks,
  1H SHTYPI Sot/Nesër dhe tabelat e statuseve në raportet M2 dhe M3.
  Tabelat ditore në Development, Graphic Design dhe Product Content shfaqin
  anulimin, përfshirë My View.
  Takimet interne me KA kufizohen te Zhvillimi. Detyrat ndjekin datat e
  planifikimit, caktimet dhe simbolet KA/GENT/F; detyrat personale përdorin
  prefikset KA/Genti të raporteve M1/M3.
  Në ekran, kartat e detyrave përdorin ngjyrën për statusin. Teksti i statusit
  mbetet i disponueshëm për lexuesit e ekranit dhe në Excel.
  Personat e caktuar në kartat e detyrave përdorin të njëjtin rregull inicialesh
  si Common View. Excel shfaq emrat e plotë.
  Kopjet me të njëjtin burim ose grup shfaqen në një rresht për pikë, me
  personat, simbolet dhe komentet e bashkuara edhe në Excel.
  Hapja e një përgjigjeje në M1 e shënon automatikisht pikën në checklistën
  ekzistuese, që lexohet edhe në Excel. Mbyllja e përgjigjes nuk e heq shenjën.
  Pikat e hapura rikthehen për datën e raportit dhe përdoruesin në të njëjtën
  skedë të shfletuesit, si në Department ashtu edhe në My View.
  Takimet interne me KA dhe pyetjet për KA/Gentin shfaqen nën të njëjtën
  pikë me një tick, edhe në Excel. Për checklistat ekzistuese përdoret
  tick-u i pikës së parë të çiftit sipas rendit të ruajtur.
  Kur të dyja listat e KA/Gentit janë bosh, “Nuk ka për sot.” shfaqet pranë
  pyetjes dhe pika shënohet direkt me ✓ në Department dhe My View.
  Excel vendos përgjigjen me ngjyra poshtë pyetjes përkatëse në të njëjtën
  checklistë. Ndryshimi i rendit dhe redaktimi i pyetjes ruajnë lidhjen me
  përgjigjen. Pikat për vizitorët FRG dhe diskutimin e detyrave AM/PM në M1
  shfaqen vetëm me titullin dhe kutinë e shënimit, në Department dhe My View.
  Te pikat e M1 pa panel, klikimi në gjithë rreshtin ndryshon shenjën ✓.
  Excel vazhdon të lexojë shenjën nga checklist-a dhe tekstin nga raporti.
  Në M1, “YES” (Diskutuar) dhe “Close” përdorin pamjen e butonave të PX Notes
  direkt te çdo shënim në Department dhe My View. Numërimi fillon te shënimet
  e zakonshme dhe vazhdon te grupi “Email-et”. “Close” ruan `status: CLOSED`
  dhe “YES” ruan `is_discussed: true` përmes API-së së PX Notes. Të dyja e heqin shënimin
  nga lista e PX Notes të padiskutuara. Kontrollo filtrat në M1 dhe M2 të
  Development, Export Excel, Morning Report, After Break Report, 1H Reports,
  1H SHTYPI Tomorrow dhe M1 PIKAT për importet Gmail. Chat-i i Teams Personal
  mbetet pikë manuale.
  Në Development M1, shënimet nga email-et mblidhen nën “Email-et” me grup
  fillimisht të mbyllur. Rreshtat e hapur shfaqin titullin e shkurtër dhe
  veprimet “YES” dhe “Close”. Excel përdor tekstin e raportit.
  Development M1, M2 dhe M3 përjashtojnë `EM INFO PX` nga përgjigjet e PX Notes
  në Department View, My View dhe Export Excel.
  Në të dyja pamjet, `+` te titulli kërkon tekstin origjinal të emailit
  nga `/ga-notes/{id}/email`. Për shënimet pa tekst origjinal, paneli tregon
  detajet e ruajtura dhe lidhjen e emailit kur është e disponueshme.

- Development → Meetings → M2 përdor të njëjtën checklistë në Department
  View, My View dhe Excel-in e takimeve të brendshme. Hapja e një pike e shënon
  automatikisht dhe paneli rikthehet për datën e raportit në të njëjtën skedë
  të shfletuesit. Për pikat pa panel, klikimi në gjithë rreshtin ndryshon ✓.
  Kur lista e dorëzimeve te GA është bosh, pika shfaq “Jo” pranë pyetjes dhe
  shënohet direkt në rresht. Hapja dhe rifreskimi i
  pikave lexojnë email-et nga kutia IT dhe PX Notes të padiskutuara nga
  08:00 deri në momentin e kontrollit, me kufi në 12:00. Leximi i email-eve
  ripërdor lidhjen e After Break Report. Subjekti i emailit hap tekstin
  brenda pikës në Department dhe My View.
  Nëse Outlook kthen URL-në, aty mund të hapet edhe emaili origjinal.
  Te pika IT/STD, «Diskutuar» dhe «Close» ruhen sipas ID-së së email-it
  origjinal në Development M2. Email-et mbeten të dukshme me statusin aktual
  në Department, My View dhe Export Excel. Excel përfshin edhe subjektin,
  dërguesin dhe orën. PX Notes përdor statusin e vet, ndërsa After Break Report
  lexon kutinë IT drejtpërdrejt. Grupi «Email-et» i inbox-it përdor të njëjtën
  strukturë me numërim dhe butonat «YES» dhe «Close» si grupi i email-eve në
  pikën e PX Notes. Subjekti hapet me të njëjtin kontroll +/− si në PX Notes.
  Dorëzimet GA përdorin rregullin M2/M2_M3 të M2 PIKAT, të filtruar për
  Development. Pikat për punën e paradites dhe planin PM plotësohen në takim. Si në M1,
  “YES” dhe “Close” ofrohen për çdo PX Note në Department dhe My View
  dhe përdorin statusin e përbashkët të PX Notes. Email-et e importuara
  si PX Notes grupohen nën “Email-et” me titujt e shkurtër dhe të njëjtat
  veprime. Excel përdor tekstin e plotë të raportit.

- Development → Meetings → M3 dhe Export Excel përdorin raportin ditor të
  Development M3. Pika e punës së përfunduar dhe planit të nesërm plotësohet
  manualisht. PX Notes përdorin filtrin e shënimeve të padiskutuara të M1
  dhe në ekran kanë “YES” dhe “Close”. Pika PV lexon pushimet dhe mungesat
  nga Common View për dy ditët e ardhshme të punës, për ekipin Development
  dhe pushimet për të gjithë. Department, My View dhe Export Excel tregojnë
  datën dhe orarin e secilit rresht, me etiketën e llojit përkatës.
  Dorëzimet lexojnë detyrat e Development që mbulojnë ditën e raportit me
  `M3` ose `M2_M3`. Takimet për ditën e ardhshme të punës përdorin kartat e
  M1 dhe statusin sipas datës së takimit. Takimet interne dhe externe janë
  nga të gjitha departamentet. Titulli i vjetër i pikës 5 me GA/KA/Gent
  shfaqet si “A ka takime interne për nesër?” edhe në Excel. Kur nuk ka të
  dhëna, përgjigjja shfaqet pranë pyetjes dhe klikimi
  në rresht ndryshon ✓ në Department dhe My View. Meetings Report dhe
  M3 PIKAT përdorin rrjedhat e tyre.

- Development → Meetings → M1/M2/M3 shfaq autorin, datën dhe orën e krijimit
  për PX Notes (edhe grupin “Email-et”) në Department, My View dhe Export
  Excel. Data dhe ora përdorin zonën kohore të raportit, si postimet Discord.

- Development → Meetings → M1/M2/M3 lexon postimet nga kanali tekst
  i vetëm me emrin `#zhvillim-text` në serverin Discord të konfiguruar.
  Department, My View dhe Export Excel kontrollojnë lejet e llogarisë
  Discord të lidhur dhe të botit për historikun e kanalit. Nga 16.12.2026
  në orën 00:00, çdo postim pa reagimin 👍 shfaqet në të tria takimet,
  edhe në ditët pasuese. Rifreskimi e heq pikën kur ka të paktën një 👍
  në postimin origjinal dhe e rikthen nëse hiqet reagimi i fundit 👍.
  Butoni 👍 në Department dhe My View përdor të njëjtin postim në
  `#zhvillim-text`. PrimeFlow verifikon lejet e llogarisë së lidhur dhe
  dërgon reagimin përmes botit. Pika largohet vetëm pas konfirmimit nga
  Discord. Nëse reagimi ekziston, nuk shtohet një i dytë. Kontrollo që
  eksportet e reja të Excel të pasqyrojnë të njëjtën listë të hapur.
  Kontrollo edhe variantet e ngjyrës së lëkurës dhe postimet vetëm me foto.
  Fotot e bashkëngjitura shfaqen si miniatura dhe hapen në panelin e pamjes
  paraprake. Skedarët e tjerë hapen nga lidhja me emrin e tyre. Rifreskimi i
  raportit lexon lidhjet e reja nga Discord. Excel përfshin autorin, orën,
  tekstin, emrat e skedarëve dhe lidhjen e mesazhit origjinal në Discord.
  Pamja paraprake ripërdor komponentin e bashkëngjitjeve të përgjigjeve të
  stafit në M1/M2 dhe në Admin → 1H Reports.

- Arsyeja `PV` pranohet pa koment në raportin ditor RLZ, te shtyrjet e
  detyrave dhe në përgjigjet M2 që përdorin listën e arsyeve. Kontrollo
  Development, Graphic Design, Product Content (edhe My View), Finance,
  Task Details, Weekly Planner, PX Notes/PX JAV, Realization, Kontrollin
  ditor RLZ, M2 Post-Break, M2/M3 PIKAT, eksportet dhe Discord M2. Arsyeja
  ruhet në `task_daily_rlz_states` pas migrimit 0210. Mbyllja si DONE e detyrave
  që kërkojnë koment për rezultatin përdor një rregull më vete.
- `Planifikim javor` (`WEEKLY_PLANNING`) është arsye për shtyrjen e datës
  Start/Due në dialogun e përbashkët dhe në kërkesat e shtyrjes në Discord.
  Ruhet pa koment dhe shfaqet te historiku, Realization ditor/javor, Kontrolli
  ditor RLZ, M1/M2/M3 dhe eksportet që lexojnë evidencën e shtyrjes.
  Lista e shpjegimeve të zakonshme te RLZ dhe M2 ruan opsionet e saj. Për
  bazat ekzistuese, migrimi `0218_weekly_planning_reason` lejon kodin e ri.

- Detyrat e projekteve PCM përdorin dialogun e përbashkët kur Start Date
  ose Due Date shtyhet nga projekti, Task Details, My View, Common View,
  planifikuesit, PX Notes ose PX JAV. Kontrollo fazat e projektit, anulimin
  dhe historikun e shtyrjeve në Realization, raportet M1/M2/M3, PIKAT dhe
  eksportet përkatëse. Rillogaritja automatike e afateve të VS/VL regjistron
  arsyen dhe shpjegimin e vet.

- Fast Tasks të caktuara GA-së kërkojnë arsye për shtyrjen e Start Date ose
  Due Date dhe koment sipas arsyes së zgjedhur. Rregulli i përbashkët vlen
  nga Admin Tasks, Task Details dhe pamjet e tjera që ruajnë të njëjtën
  detyrë ose kopjet e saj. Kontrollo dialogun, anulimin dhe arsyen në
  historik, Realization, M1/M2/M3 dhe PIKAT.

- Done në Finance, Edit për detyrat e redaktueshme në Finance dhe System Task Instances, si dhe Edit te
  All Today në Product Content përdorin përgjigjen e API-së së detyrës për të
  kërkuar komentin e përgjegjësit ose arsyen e përjashtimit të administratorit
  apo menaxherit. Kontrollo caktimin e instancës, anulimin, detyrat me koment
  të ruajtur dhe gabimet e strukturuara. Mbyllja e detyrave sistemore te My
  View në Development, Graphic Design dhe Product Content shfaq mesazhin e
  API-së si për instancat ashtu edhe për rrjedhën sipas shabllonit.
  Te Admin Tasks, veprimi Done për detyrat e caktuara GA-së e lejon
  mbylljen pa koment nga një përgjegjës, administrator ose menaxher.
  API-ja verifikon caktimin aktual të GA-së dhe zbaton përjashtimin në
  kërkesën që ndryshon vetëm statusin. Lidhjet BZ me GA dhe konfirmimi
  i caktuar GA-së nuk llogariten si caktim i detyrës. Statusi DONE
  vazhdon në rrjedhën e zakonshme të Realization dhe raporteve.

- **BZ M3** te **Reports & Control → Meetings** lexon simbolet M2, M3 dhe M2/3
  të detyrave të planifikuara për datën e raportit dhe lidhjet aktive
  PrimeFlow–Discord të punonjësve. Përdor historikun e simboleve për datat
  e kaluara kur është i disponueshëm. Lexon vetëm kanalin
  `#det-nga-stafi-per-ga` me botin e përmendjeve dhe kontrollon titullin
  dhe autorin deri në 12:15 për M2 dhe deri në 16:30 për M3. M2/3 kërkon dy
  postime, me ndarje në 12:15. Kontrollo mesazhet e vonuara, identitetet e
  palidhura, titujt e dyfishtë dhe mungesën e qasjes në historikun e kanalit.
  Tabelat e dorëzimeve në M1, M2 dhe M3 PIKAT përdorin të njëjtin kontroll
  të Discord për çdo përgjegjës. M1 dhe M2 përdorin M2 në 12:15, M3 përdor
  M3 në 16:30. Kontrollo faqet, pamjet paraprake, emailin dhe eksportet
  Word, PNG dhe Excel. Common View mbetet burimi i simboleve të detyrave.
  Raporti shfaq inicialet
  dhe departamentin e secilit përgjegjës, përdor renditjen e Weekly Planner
  dhe Common View, si dhe ngjyrat e tabelave M3 për statusin, deadline dhe
  theksimin e detyrave 08:00 (përfshirë EM të detyrave josistemore).
  Paraqet veçmas grupet M2, M2/3 dhe M3 në këtë rend. Çdo rresht hyn në një
  grup sipas afateve që kontrollohen dhe grupi M2/3 i shfaq të dyja kolonat.
  Kolonat automatike Po/Jo nxjerrin Jo pas afatit kur historiku është lexuar
  drejtpërdrejt. Në BZ M3, e gjithë qeliza është e gjelbër për Po dhe e kuqe
  për Jo. Dorëzimi i vonuar shënohet te teksti i qelizës. Kur leximi direkt
  mungon, arkivi ekzistues i kanalit mund të konfirmojë një postim të gjetur.
  Në BZ M3 dhe M1/M2/M3 PIKAT, “Shiko dorëzimin” hap tekstin e postimit të
  verifikuar për atë kolonë dhe liston skedarët. Parapamja, emaili dhe Word
  shfaqin lidhjet e skedarëve kur vijnë nga leximi direkt. Excel dhe PNG
  shfaqin tekstin, emrat e skedarëve dhe adresën e postimit, me lidhje
  të klikueshme në Excel. Nga arkivi shfaqen emrat dhe lidhja e postimit.
  Rreshtat e dorëzimeve përdorin datën e raportit për shenjën e pauzës.
  Titulli që krahasohet me postimin e Discord-it ruhet pa etiketën e pauzës.
  Komentet ruhen sipas datës, detyrës
  dhe përgjegjësit në `discord_task_delivery_comments` (migrimi 0209).
  Kolona «DORËZUAR?» në My View të Development, Graphic Design, Product
  Content dhe Finance përdor simbolet e dorëzimit sipas personit dhe datës.
  M2/M3 shfaq dy zgjedhje të pavarura. PO është e gjelbër dhe JO e kuqe;
  JO ruhet vetëm me koment. M1/M2/M3 PIKAT, preview, email, Word, PNG,
  Excel dhe BZ M3 shfaqin përgjigjen My View pranë verifikimit të Discord.
  Printimi Daily/All Today dhe Excel i Daily Report shfaqin të dyja
  përgjigjet me komentin sipas personit. Finance përdor eksportin e vet.
  Kolona shfaqet në ekran, printim dhe Excel kur të paktën një rresht i
  përfshirë ka simbol M2, M2/3 ose M3, edhe në pritje të përgjigjes.
  Pika 2 i shfaq dallimet në slote, simbole dhe lloj të detyrës në tri tabela,
  me një rresht për çdo detyrë brenda secilës tabelë. API-ja lidh kopjet e së njëjtës
  detyrë me identitetin e përbashkët që përdor kontrolli i zgjedhjeve.
  Personat me të njëjtën zgjedhje dhe hollësi të njëjta shfaqen së bashku.
  Kolona sipas personit përfshin edhe zgjedhjet e kolegëve që dalin vetëm te
  krahasimet. Komentet kanë kolonë më vete brenda rreshtit të detyrës.
  Tabela e llojit krahason llojin aktual të kopjes për secilin përgjegjës të
  planifikuar për datën e zgjedhur, edhe nëse detyra nuk ka slot ose simbol.
  Për shembull, kopjet e së njëjtës detyrë të projektit dalin si BLL dhe 1H
  kur kanë etiketa të ndryshme. Kjo tabelë përdoret vetëm nga BZ M3.
  Raporti i sotëm krahason slotet aktuale për datën efektive të planifikimit.
  Për datat e kaluara tabela përdor slotin e fundit të disponueshëm në
  historik për secilin person. Simbolet e vendosura shfaqen me të kuqe.
  Titulli shfaqet një herë, me pjesën e mbetur pas kontrollit +/−.
  Tabelat ndjekin ngjyrat e statusit dhe renditjen e punonjësve nga Weekly Planner. Editorët
  e detyrave kërkojnë koment kur zgjedhja individuale ndryshon nga zgjedhjet
  e kolegëve. Dialogu i slotit në aplikacion, Discord M3 dhe asistenti Discord
  lejojnë zgjedhjen e një sloti të shfaqur të kolegut për detyrën dhe datën
  përkatëse. Ruajtja riprovon kontrollet e zakonshme, përfshirë Bllok PM në
  16:00 dhe komentin nëse mbeten zgjedhje të ndryshme. Në PX Notes/PX JAV
  ndryshohet vetëm sloti i përgjegjësit të treguar dhe AM/PM i atij sloti.
  Ruhet vlera e mëparshme, zgjedhja, homologët dhe arsyeja në
  historikun e ndryshimeve. Për rreshtat e përbashkët zgjedhja individuale
  lexohet në My View, Common View, Task Details dhe te dorëzimet për M2/M3.
  Ndryshimi i llojit te kopjet për përgjegjës përdor të njëjtin konfirmim si
  sloti dhe simboli. Arsyeja nga editimi i detyrës, PX Notes/PX JAV ose nga
  Discord shfaqet në kolonën Komenti të tabelës së llojit në BZ M3. Kontrollo
  që ruajtja e kopjes të mos mbishkruajë llojin e kolegëve dhe që një kërkesë
  Discord e konfirmuar të riprovojë vetëm veprimet e paruajtura.
  Kontrollo edhe Development, Graphic Design, Product Content dhe Finance,
  "Për të gjithë" në Common View, 1H SHTYPI, 1H Reports, M1/M2/M3 PIKAT,
  PX Notes/PX JAV dhe Discord që përdorin burimet e tyre të raportimit.
  Pika 3 liston detyrat aktive 1H pa slot sipas datës dhe përgjegjësit.
  Kontrollon zgjedhjen individuale, slotin e ruajtur për datën dhe slotin
  bazë në këtë radhë. Data e slotit ndjek kalimin e Common View pas 16:00,
  dhe të premten pas 15:50 (`backend/app/services/one_h_slots.py` dhe
  rifreskimi në `frontend/src/lib/use-visible-refresh.ts`). Ngrirja e
  1H SHTYPI Today/Tomorrow ndjek të njëjtën orë: 16:00, të premten 15:50
  (`today_print_report_freeze.freeze_at`, skripti i deploy-it dhe
  `frontend/src/lib/shtypi-freeze.ts` për tekstet). Kontrolloji bashkë kur ndryshon ora.
  M3 End of Day, pika 12, përdor përzgjedhjen 1H NO SLOT të SHTYPI Tomorrow
  për ditën e ardhshme të punës. Kontrollo caktimin dhe heqjen e slotit për
  atë datë, si edhe preview, emailin dhe eksportet e M3 pas rigjenerimit.
  Common View dhe 1H Reports kanë paraqitjet e tyre për 1H pa slot.
  M1 Start of Day ka tabelën «DETYRAT 1H PA SLOT SOT» para riorganizimit.
  Lexon slotet e datës së raportit dhe përdor përzgjedhjen e SHTYPI Today,
  duke përfshirë detyrat e përfunduara në atë datë. Kontrollo ekranin,
  preview, emailin dhe eksportet e M1, si dhe përzgjedhjen e Tomorrow në M3.
  Pika 4 liston punonjësit pa 1H në 10:00, pa detyrë personale me një person
  tjetër në AM dhe pa simbol F në AM, vetëm kur mungojnë të tria. Përdor
  datën e raportit për përzgjedhjet individuale, mungesat tërëditore dhe
  renditjen e Weekly Planner. Common View llogarit mbulimin e vet për 10:00.

- INFO PX dhe EM IT në pikën 5 të M1 lexojnë tekstin nga Inbox-et e Outlook-ut
  me Microsoft Graph `Mail.Read`. Çdo përdorues i kyçur që hap M1 mund ta
  shohë tabelën dhe vetëm administratori autorizon mailbox-in. Rifreskimi
  ruan nga një PX Note për çdo ID mesazhi dhe mailbox, me prefiksin
  `EM INFO PX:` ose `EM IT:`. Kontrollo pikën e shënimeve në M1,
  M2 Post-Break, M1 PIKAT, 1H Reports, SHTYPI Tomorrow dhe Excel të PX Notes,
  si edhe përjashtimin nga API-ja publike. Tabela e Outlook-ut në pikën 5
  lexohet veç përmbajtjes së draftit.

- EM PX EU lexon Inbox-in e Gmail për intervalin e M1 me `gmail.readonly`. Një
  administrator autorizon llogarinë `primex.eu@gmail.com`. Hapja ose rifreskimi
  i tabelës në pikën 5 ruan një PX Note për çdo mesazh të përzgjedhur me prefiksin
  `EM PX EU:`. INFO PX, IT, PX EU dhe Gmail-i i etiketuar përjashtojnë
  njoftimet e dërguara nga Discord me subjektin “mentioned you in” përpara
  leximit të trupit të email-it. PX Notes, Excel dhe listat e shënimeve në raportet e
  rigjeneruara filtrojnë edhe njoftimet e importuara më herët sipas dërguesit
  dhe subjektit origjinal. Kontrollo gjithashtu Development M1, M2 dhe M3,
  të cilat përdorin të njëjtin lexim të shënimeve.
  Verifiko filtrin Email në PX Notes, shënimet
  në M1, M2 Post-Break, M1 PIKAT, 1H Reports, SHTYPI Tomorrow, Excel të PX Notes
  dhe përjashtimin nga API-ja publike. Tabela burimore shfaqet në ekranin e M1.

- Zarfi jeshil identifikon shënimet nga emaili në PX Notes, PX JAV, burimin te
  Weekly Planner, Weekly Planner Short dhe shënimet manuale që shfaqen në Watch. Në tabela është
  lart majtas. M1, M2 Post-Break, M1 PIKAT, 1H Reports, 1H SHTYPI Tomorrow dhe
  Development M1/M2/M3 e shfaqin pranë titullit ose mbi të. Forward dhe Reply
  shfaqen poshtë titullit kur njihen nga subjekti. Kontrollo kuptimin e shenjës
  në pamjet e raporteve, printim, HTML dhe dokumentet Excel, Word, PNG ose PDF
  që përmbajnë vetë shënimin.
- Kartat e detyrave me prefiks emaili kanë zarf 44 px në Common View,
  1H SHTYPI Today/Tomorrow, Development, Graphic Design, Product Content,
  My View, Finance, Open Tasks, Admin Tasks dhe Task Details. Kontrollo
  Common View në printim, HTML të ruajtur dhe eksportet Excel, Word e PNG
  të SHTYPI. Provo tituj me iniciale përpara prefiksit dhe një detyrë të
  zakonshme pranë tyre.

- M1 dhe M2 Post-Break përdorin të njëjtin lexim të Inbox-it për Gmail dhe
  Yandex. Për Gmail, kontrollo që rezultati bosh të vijë si JSON dhe të
  shfaqet si interval pa email. Për të dy ofruesit, kontrollo riprovën pas
  ndërprerjes dhe që një gabim i vazhdueshëm të mbetet i dukshëm.

- Sinkronizimi automatik i INFO PX, IT dhe PX EU punon në
  prapavijë, edhe kur M1 ose M2 nuk hapen apo gjenerohen. Leximi fillestar
  përfshin 48 orët e fundit. Sinkronizimet pasuese vazhdojnë nga pika e
  ruajtur për secilën kuti dhe riprovojnë kur leximi ose importi dështon.
  Kontrollo PX Notes dhe eksportin Excel, shënimet në M1, M2 Post-Break,
  M1 PIKAT, 1H Reports, 1H SHTYPI Tomorrow dhe Development M1/M2/M3.
  Tabelat burimore të M1 dhe M2 vazhdojnë të përdorin intervalet e raporteve.

- «Rregullat e emailit» janë në menunë kryesore pranë PX Notes. Kur krijohet
  një rregull, zgjidhet INFO PX, EM IT, PX EU ose «Të gjitha kutitë».
  Ndryshimi i kutisë bëhet në të njëjtin formular. Rregullat ekzistuese
  të INFO PX ruajnë kutinë e tyre.
  Çdo përdorues i kyçur mund të shohë, provojë, krijojë, editojë dhe ndryshojë
  statusin e rregullave të përbashkëta. Rregullat e reja ruhen joaktive.
  Formulari e krijon rregullin nga kategoria dhe kushtet, pa emër të shkruar
  me dorë. Kolona «Krijuar nga» merr inicialet nga auditi i krijimit dhe
  ruan autorin kur një përdorues tjetër editon ose ndryshon statusin.
  Tabela shfaq rregullat aktive në hapje. Butoni «Shfaq joaktivet» përfshin
  edhe ato joaktive. Filtrat e kutisë dhe të krijuesit veprojnë bashkë mbi listën.
  Te filtri i kutisë, «Të gjitha» heq përzgjedhjen e kutisë, ndërsa
  «Rregulla për çdo kuti» shfaq rregullat e përbashkëta për të gjitha kutitë.
  Prova përdor dërguesin dhe subjektin e Inbox-it për 7 ditët e fundit dhe
  i shfaq përputhjet ose gabimet për secilën kuti. Leximi i përbashkët zbaton
  rregullat aktive të kutisë dhe ato të të gjitha kutive para kërkesës për
  trupin e mesazhit, si në sinkronizimin automatik,
  ashtu edhe në M1 Start of Day dhe gjatë gjenerimit të M2 Post-Break. PX Notes
  të importuara më herët dhe snapshot-et e ruajtura të M2 ruhen. Kontrollo
  importin e ri, Excel-in e PX Notes, M1 PIKAT, 1H Reports, 1H SHTYPI Tomorrow
  dhe shënimet në Development M1/M2/M3. Tabela e email-eve në Development M2
  lexon EM IT dhe zbaton rregullat për EM IT ose të gjitha kutitë. Verifiko
  filtrimin para trupit në Outlook dhe Gmail, dhe përjashtimin
  ekzistues të shënimeve të emailit nga API-ja publike.
  Migrimi `0239_mailbox_email_rules` vjen pas `0238_meeting_note_pages`.
  Kur mungon tabela, lista e rregullave shfaq statusin e migrimit në pritje.

- Pika 5 e M1 shfaq tabelat e kutive postare. Normalizimi heq tabelat e
  vjetra të detyrave EM nga draftet e ruajtura, pamja paraprake dhe
  përmbajtja e email-it dhe e eksporteve të M1. Kontrollo që tabela e
  mesazheve Gmail të mbetet e dukshme kur është e disponueshme.

- Tabelat e inbox-it INFO PX, IT, HF dhe PX EU në pikën 5 të M1 përdorin
  të njëjtin komponent. Rreshti shfaq prefiksin me orën, dërguesin dhe
  subjektin. Butoni `+` hap tekstin e plotë dhe `−` e mbyll. Kontrollo
  të katër kutitë, përfshirë email-et me tekst të gjatë. Importi i ri përdor
  konfigurimin OpenAI të PrimeFlow për të përmbledhur subjektin dhe tekstin e
  email-it. Shënimi ruhet me prefiksin, orën, klientin ose projektin (ose
  subjektin kur nuk identifikohet një emër), një përmbledhje dhe hapat e
  numëruar. Kontrollo filtrin Email, eksportin Excel, M1, M2 Post-Break,
  M1 PIKAT, 1H Reports dhe 1H SHTYPI Tomorrow. Importet ekzistuese ruhen
  me ID-në e tyre; vetëm përmbledhjet që dështojnë riprovohen me Rifresko.
  Listat e PX Notes, M1/M2, M1 PIKAT dhe preview-të e 1H Reports e SHTYPI
  Tomorrow shfaqin titullin për shënimet nga email-et. Butoni `+` hap
  përmbledhjen dhe hapat e ruajtur, ose detajet e shënimit manual. Lidhja
  «Hap emailin origjinal» hap email-in te ofruesi kur URL-ja është ruajtur.
  Në PX Notes, «Hap në Outlook Classic» përdor kutinë dhe `Message-ID` të
  importit. Windows kërkon komponentin lokal te `desktop/outlook`. Provo
  kutitë individuale dhe të deleguara, importet e vjetra pas rifreskimit,
  mesazhin e zhvendosur dhe hapjen web për New Outlook. M1, M2, M1 PIKAT,
  1H Reports dhe SHTYPI Tomorrow vazhdojnë të përdorin lidhjet web.
  PX Notes, M1 Start of Day, M2 Post-Break dhe M1 PIKAT shfaqin etiketën
  Forward ose Reply nga prefiksi i subjektit origjinal. Për shënimet EM
  manuale përdoret prefiksi pas orës në kryerresht. Te prefikset e njëpasnjëshme
  etiketa ndjek prefiksin e parë.
  Importet e vjetra që kanë vetëm kopje të email-it shfaqin statusin se
  përmbledhja nuk është ruajtur. Hapja e tekstit te
  kutitë e M1 dhe te shënimet përdor scroll brenda një kutie me lartësi të
  kufizuar. Për
  titullin përdoret formati `EM INFO PX: 08:00 PURIS – HOME24`. Kur një
  shënim i tillë kthehet në detyrë, `08:00` është shenja e prioritetit dhe
  sloti i detyrës 1H është `10:00`. Ora e pranimit ruhet te koha e importit.
  Pika 9 e M1 thekson edhe kryerreshtin e shënimeve me titull EM të shkruar manualisht.
  M1, M2, M1 PIKAT, 1H Reports dhe 1H SHTYPI Tomorrow rendisin shënimet
  e email-eve pas shënimeve të tjera, me të njëjtin rend brenda secilit grup.
  Kontrollo numrat e rreshtave dhe lidhjet e email-it e të bashkëngjitjeve kur
  hapen draftet e ruajtura me renditjen e vjetër.
  Kur një import i vjetër do të shfaqte vetëm prefiksin dhe orën, titulli merr edhe
  subjektin me shkronja të mëdha. Ruhet veçmas subjekti origjinal.
  Për importet e vjetra, API-ja lexon kopjen burimore nga shënimi ose nga
  metadata e plotësuar në sinkronizimin pasues. Daljet statike të gjeneruara
  nga shënimet përdorin rreshtin e shkurtuar.

- Renditja e pikave në M1 Start of Day përdoret edhe nga preview-ja, teksti
  dhe emaili me bashkëngjitjet Word/PNG, në dërgimin manual dhe automatik.
  Tabela automatike «A KA KOMENTE NE PF?» qëndron mes reagimeve të GA dhe
  Notes. Gjenerimi merr komentet e padiskutuara të detyrave, me ose pa
  simbol, nga 16:30 e ditës së mëparshme deri në kohën e gjenerimit për
  datën e raportit. Vetëm ndryshimi i simbolit nuk krijon rresht. Kontrollo që
  daljet e M1 përdorin tabelën e ruajtur, si edhe renditjen e pyetjeve të
  shtuara nga M1 ose Common View.
  Pyetja e fundit «A KA RIORGANIZIM?» ruan BZ M1 si checkbox PO/JO, komentin dhe përgjigjet
  PO/JO për nënngarkesë e mbingarkesë në draftin e datës. Një përgjigje PO
  ose një mungesë/vonesë nga tabelat e M1 hap pyetjen «SI BËHET RIORGANIZIMI?».
  Mungesa/vonesa hap edhe fushën e shkaktarit. Rigjenerimi ruan përgjigjet
  e datës dhe paraqitja në preview, email, Word dhe PNG ndjek të njëjtat kushte.

- Tabela «ARSYET E DETYRAVE» te riorganizimi në M1 Start of Day, M2
  Post-Break, M3 End of Day dhe M1/M2/M3 PIKAT PËR RAP lexon arsyet e
  ruajtura nga My View/Daily Report (Development, Graphic Design, Product
  Content dhe Finance), shtyrjet dhe përgjigjet Discord që ruhen në
  `task_daily_rlz_states`. M1 nis në 16:30 të ditës paraardhëse kalendarike,
  M2 në 08:00 dhe M3 në 11:45 në datën e raportit. Kufiri i sipërm është
  çasti i gjenerimit në zonën kohore të raporteve. Për sqarimin ditor
  përdoret ora e përditësimit, kurse për shtyrjen ora e auditit. Gjenerimi ruan
  datën, personin, titullin, arsyen dhe komentin për secilin regjistrim.
  Përmbledhja dhe tabela filtrojnë arsyet sipas raportit. M1 ndjek
  08:00 / DL AM / DUE SOT. M2 merr vetëm detyra AM nga këto kategori.
  M3 merr 08:00, Deadline dhe Due Sot për gjithë ditën. Për një shtyrje,
  kontrollo datat që detyra kishte para ndryshimit. Raportet e ruajtura
  i marrin filtrat e rinj kur rigjenerohen.
  Arsyet e shtyrjeve lexohen edhe nga historiku i detyrës kur shpjegimi
  ditor është zëvendësuar. Ndryshimet e fillimit dhe afatit me të njëjtën
  arsye shfaqen një herë. Regjistrimet ruhen edhe për stafin në mungesë.
  Kontrollo ruajtjen e përgjigjeve manuale pas rigjenerimit, mungesën e
  dublimit kur M3 ka një pyetje manuale për riorganizim, preview-n, emailin
  manual dhe automatik, dhe eksportet Word/PNG/Excel sipas raportit.
  Dërgimi i PIKAT për ditën aktuale rifreskon të dhënat, duke përfshirë edhe
  arsyet që janë ruajtur pas hapjes së preview-së.
  Faqet e raporteve e mbajnë tabelën të mbyllur si parazgjedhje. Shenja +
  e hap dhe − e mbyll. Kur hapet pa rreshta, mesazhi dallon draftet e
  ruajtura pa të dhënat e arsyeve.
  Të gjashtë raportet shtojnë te komenti ose përgjigjja e riorganizimit
  nga një rresht të numëruar për çdo kombinim unik të inicialeve, arsyes
  dhe detyrës, p.sh. `1) EF: PROBLEM TEKNIK- 1H RAP`. Përmbledhja del edhe në parapamje,
  email dhe eksportet përkatëse, duke ruajtur veçmas përgjigjen manuale.
  Heqja e një pike nga lista e numëruar përjashton regjistrimet që përbëjnë
  atë pikë nga përmbledhja, tabela dhe daljet e të njëjtit raport. Përjashtimi
  ruhet në të dhënat e raportit dhe zbatohet pas rigjenerimit manual, automatik
  ose nga Discord në M2/M3 PIKAT. Arsyet e detyrave në burim ruhen.
  Titujt në përmbledhjen dhe tabelën e riorganizimit shfaqin vetëm
  rreshtin e parë jo bosh si tekst të pastër. Në M3 End of Day,
  riorganizimi është pika e fundit e redaktueshme edhe kur mungon nga
  drafti i vjetër. Aliaset e pyetjes bashkohen duke ruajtur përgjigjen.
  M3 End of Day përdor formularin e përbashkët me BZ M3, KOMENT,
  NËNNGARKESË, MBINGARKESË, planin dhe shkaktarin. Përgjigjja e vjetër
  me tekst të lirë lexohet si KOMENT.

- «A KA RIORGANIZIM?» shfaq të gjashta fushat në M2 Post-Break Summary
  (pika e fundit), M1 PIKAT PËR RAP (pika 8) dhe M2 PIKAT PËR RAP (pika 7, në fund).
  Secili raport ruan përgjigjen te drafti i vet për datën dhe e përdor në
  preview, email dhe eksportet përkatëse. Kontrollo ruajtjen pas rigjenerimit,
  përgjigjet e vjetra dhe që pyetja e njëjtë nga Common View të mos
  krijojë dublim në M2 Post-Break Summary. M1 Start of Day dhe M3 mbajnë
  formularët dhe të dhënat e tyre.

- Leximi i kutive postare të M1 dhe M2 ndan intervalin me përgjigjet e GA.
  M1 nis në 16:30 të ditës paraardhëse, ose të ditës së fundit të punës
  kur raporti është i së hënës. M2 nis në 08:00 të datës së raportit.
  Përdor orën e gjenerimit të ruajtur me përgjigjet e GA. Verifiko
  rifreskimin e M1 dhe pilotin Gmail, gjenerimin e M2, preview, email-in
  dhe eksportet kur përmbajnë tabela email-esh. Tabelat e inbox-it në M1
  dhe M2 hapin edhe lidhjen origjinale kur ajo vjen nga ofruesi.

- Pika «(GA) EMAILS TE REJA?» në M2 Post-Break përdor të njëjtat katër
  inbox-e si M1. Gjenerimi ruan email-et e mbërritura në datën e raportit
  nga 08:00 deri në çastin e gjenerimit, në zonën kohore të raporteve.
  Ekrani i M2 lejon hapjen e tekstit të plotë. Preview-ja, teksti dhe
  dërgimi manual/automatik me bashkëngjitje marrin dërguesin, subjektin
  dhe orën nga po ai gjenerim. Leximi i M2 nuk krijon PX Notes.
  Ekrani shfaq statusin e të katër kutive edhe para gjenerimit, përmes
  `/microsoft-mail/status`. Statusi lexon konfigurimin dhe autorizimet
  e ruajtura, ndërsa HOMEFACE verifikohet kur lexohet inbox-i.
  Kontrollo kufijtë e orarit dhe që pyetja e vjetër manuale të mos
  rikthehet përmes drafteve të ruajtura ose sinkronizimit me Common View.

- Pika «EMAILS TE REJA?» në M1 Start of Day ka edhe një pilot lokal për leximin e subjektit,
  dërguesit, orës dhe përmbajtjes
  nga etiketa `PrimeFlow-M1-Test` në Gmail. Tabela e pilotit hyn në ekranin
  M1, preview, dërgimin manual dhe automatik, tekstin dhe bashkëngjitjet e M1.
  Tabela rendit DËRGUESI, PËRMBAJTJA dhe ORA dhe përdor gjerësi të kufizuar
  për titullin dhe dërguesin në ekran dhe në formatet e raportit.
  Kontrollo gjenerimin, rifreskimin pa dublime dhe ruajtjen e historikut të
  raporteve të dërguara. Ekrani dhe preview i ditës aktuale rifreskojnë Gmail-in
  edhe pas dërgimit, pa shkruar mbi raportin e ruajtur. Tabela e Gmail nuk
  krijon detyra të PrimeFlow.

- Kutia HOMEFACE në Yandex është çlidhur. M1, M2, rregullat e emailit dhe
  sinkronizimi në sfond lexojnë vetëm tri kutitë aktive. Kontrollo refuzimin
  e burimit `hf` në API. PX Notes, detyrat dhe raportet që janë krijuar më
  herët ruhen. M2 shfaq kopjet ekzistuese të email-eve në arkiv pa kontrolle
  lidhjeje ose rifreskimi. Rigjenerimi lexon vetëm kutitë aktive.

- Importi lokal Gmail në PX Notes përdor etiketën `PrimeFlow-M1-Test` dhe
  një ID të qëndrueshme për çdo mesazh. Shënimet në pritje shfaqen te pika 9
  e M1, M2 Post-Break, M1 PIKAT, 1H Reports dhe 1H SHTYPI Tomorrow me
  filtrat e secilit raport. Eksporti Excel i PX Notes përfshin shënimet Gmail.
  Trupi i emailit lexohet me OAuth `gmail.readonly` dhe ruhet si tekst në
  vetë shënimin. Kontrollo tekstin në çdo dalje që lexon shënimin, si edhe
  titullin dhe përshkrimin e parambushur kur shënimi kthehet në detyrë.
  Kontrollo shënimin si të diskutuar, kthimin në detyrë dhe rifreskimin pa
  dublime. Para aktivizimit në një databazë të përbashkët, verifiko që çdo
  version aktiv i endpoint-it publik i përjashton shënimet Gmail.

- Bashkëngjitjet e PX Notes shfaqen në rreshtat përkatës te M1 Start of Day,
  M2 Post-Break, 1H SHTYPI Tomorrow dhe 1H Reports, edhe me filtrin Vetëm Notes.
  Kontrollo edhe pamjen paraprake në M1/M2. Hapja dhe shkarkimi përdorin API-në
  e autentikuar të PX Notes. Ngarkimet e reja ruajnë përmbajtjen dhe metadata-n
  në të njëjtin transaksion të databazës, që dy backend-e me disqe të veçanta
  të mund të hapin të njëjtin skedar. Kopja në disk mbetet për kompatibilitet
  dhe për skedarët e vjetër. Kontrollo preview, download dhe fshirjen e
  bashkëngjitjes pas migrimit `0199_ga_note_attachment_contents`.
  Draftet e M1/M2 dhe snapshot-et e reja të 1H SHTYPI
  Tomorrow mbajnë ID-në e Note-s. Raportet e vjetra përputhen me tekstin, inicialet
  dhe orën kur ka një burim të vetëm. Emaili, printimi dhe eksportet ruajnë formatin e tyre.

- Ctrl+V shton skedarët që clipboard-i i jep shfletuesit në New Note,
  Edit Note dhe Manage Attachments. Kontrollo tekstin e ngjitur, foton,
  dokumentin, anulimin dhe riprovimin pas gabimit. Editori i burimit
  nga Task Details dhe My View ruan skedarët në shënimin burimor të
  PX Notes ose PX JAV.
  Editorët e detyrave në My View (Development, Graphic Design, Product
  Content), Finance, Task Details, Projects, Open Tasks, Admin Tasks,
  WFC INT dhe Regjistrimet përdorin bashkëngjitjet e detyrës. Kontrollo ngarkimin,
  shkarkimin dhe fshirjen e tyre në Task Details, plus që Comments dhe
  Simbolet të hapin editorët pa veprimin e ngjitjes së skedarëve.
  Raportet që shfaqin bashkëngjitjet e shënimeve lexojnë vetëm skedarët
  e ruajtur në shënimin burimor.

- Veprimet e PX Notes në raporte lidhen me ID-në e shënimit origjinal.
  Kontrollo Close dhe Create Task te M1 Start of Day,
  M2 Post-Break, M1 PIKAT, Development M1/M2/M3 dhe 1H Reports (edhe Vetëm
  Notes). Rreshtat e këtyre pamjeve nuk kanë buton të veçantë PX Notes.
  Kontrollet shfaqen djathtas, pranë shenjës + kur shënimi ka detaje të palosura.
  Close dhe Create Task përdorin ngjyrat dhe përmasat e butonave të PX Notes.
  Pas Close ose Create Task, shënimi hiqet nga lista aktive. M1 dhe M2
  kontrollojnë gjendjen aktuale sipas ID-së edhe kur hapet një draft i ruajtur.
  Create Task përdor formularin, kontrollet dhe lidhjen me shënimin
  e PX Notes. Kontrollo që veprimet të mungojnë në 1H SHTYPI Tomorrow dhe
  në printim, email e eksporte.

- Statusi i taskut: përveç API-së dhe pamjeve, kontrollo listat e vlerave të
  pranuara në `backend/mcp_server.py` dhe udhëzimet në `discord_task_tools.py`.
  Për taskat nga PX Notes kontrollo edhe kufizimin `ck_tasks_ga_note_status_valid`.
  Provo migrimin me detyra ekzistuese në `WAITING_CLIENT` dhe
  `WAITING_CONFIRMATION`, që të dyja statuset të ruhen gjatë kalimit.
  Për taskat me sasi produktesh, kontrollo rillogaritjen e statusit në `tasks.py`
  si gjatë ruajtjes, ashtu edhe gjatë leximit, dhe përparësinë e statusit ditor
  ndaj sasive në `planners.py`. Migrimi i `PAUSED` të vjetër rikthen statusin
  e punës nga auditi kur është i disponueshëm dhe mban datat e regjistruara
  të pauzës. Kontrollo etiketën në SHTYPI Today/Tomorrow, 1H Reports,
  M1/M2/M3, PIKAT, eksportin Open Tasks dhe klasifikimin ditor në Realization.
  Pauzat e reja ruhen te `tasks.pause_periods`, me datën e fillimit dhe të
  fundit të përfshirë dhe komentin. Formulari dhe API-ja kërkojnë vetëm
  komentin, edhe për kopjet e PX Notes/PX JAV.

  Weekly Planner Short shton pauzë për një ditë pune pa interval AM ose PM
  pas ditës së parë të planifikuar, deri të premten përfshirë. Due Date
  nuk kufizon pauzën automatike. Konfirmimi rillogarit intervalet me `short_week` të
  javës. Pauzat manuale ruhen. Pamjet dhe raportet që lexojnë
  `tasks.pause_periods` pasqyrojnë këto intervale për datën e shfaqur.
  Konfirmimi dhe rihapja bëhen veçmas sipas departamentit të përgjegjësit.
  Weekly Planner shfaq intervalet «Nga Short» për departamentet e
  konfirmuara. Parapamja përfshin edhe draftet. Printimi, Excel dhe PNG i
  Short shfaqin statusin sipas departamentit. Provo të konfirmosh dhe
  rihapësh dy departamente në të njëjtën javë. Për një detyrë me të njëjtën
  ID në disa departamente, pauza e përbashkët llogaritet pasi të jenë
  konfirmuar departamentet e përgjegjësve.

  Heqja e pauzës ruan sqarimin e ditëve të mëparshme. Raportet dhe eksportet
  shfaqin komentin e intervalit që mbulon datën e raportit dhe arsyen kur
  ajo është ruajtur.
  Formularët «Nga» dhe «Deri» ruajnë `pause_from` dhe kohëzgjatjen përfshirëse
  `pause_days` veç statusit. Kërkesat e vjetra pa `pause_from` fillojnë sot.
  Një pauzë e planifikuar mund të ndryshohet ose të hiqet para fillimit.
  PX Notes, PX JAV dhe Edit Note nga raportet lexojnë datat e pauzave nga
  `/tasks/by-ga-notes/summary`. Editori paraqet bashkë datat e njëpasnjëshme
  të pauzës edhe kur një ndryshim e ka ndarë historikun në disa intervale.
  Te Edit Note, kontrollo fushat për secilin përgjegjës në dialog të ngushtë
  dhe të gjerë. Butoni i pauzës dhe datat e saj kanë rresht më vete, ndërsa
  Start date dhe Due date duhet të tregojnë datën e plotë.
  Fusha «Nga» shfaq fillimin e ruajtur, ndërsa ruajtja ndryshon nga sot e tutje.
  Kontrollo rihapjen e formularit pasi të zgjatet një pauzë, fillimin e
  ruajtur të një pauze aktive dhe shfaqjen e një pauze të ardhshme në formular.
  Kontrolli i përbashkët i pauzës merr datat ISO të vlefshme nga `DateInput`.
  Provo shkrimin e datave dhe kalendarin, pastaj kontrollo `pause_days` në
  kërkesë dhe intervalin pas rihapjes. Përfshi edhe formularët e detyrave në
  My View, Development, Graphic Design, Product Content, Finance, Weekly
  Planner, Open Tasks, Admin Tasks, Task Details, System Task Instances dhe Projects.
  Weekly Planner, Common View dhe 1H SHTYPI Today/Tomorrow shfaqin intervalin te
  rreshti i pauzuar për datën e zgjedhur. 1H Reports përdor datën e raportit
  për të përjashtuar detyrat në pauzë nga listat e slotit.
  Monthly Planner, pamjet ditore të departamenteve dhe
  Realization përdorin të njëjtin interval. Open Tasks dhe eksporti i tij
  kontrollojnë datën aktuale. Tabelat ditore M1, M2 dhe M3 përdorin datën e
  raportit për treguesin e pauzës.
  Sfondi gri dhe etiketa `Pauzë` përdoren në My View dhe Department View
  (Development, Graphic Design, Product Content), Finance, Common View,
  Weekly/Monthly Planner, Realization, Open Tasks, Admin Tasks dhe faqet e
  projekteve. Etiketa e përbashkët «PAUZË» ka tekst 13 px dhe sfond më të
  theksuar. Në Weekly Planner etiketa nuk aktivizon stilin e përbashkët të
  rreshtit: vetëm kutia e detyrës (projekt, sistemore ose e shpejtë) merr
  sfond gri, ndërsa arsyeja dhe komenti shfaqen mbi etiketë me maus.
  Paleta gri e rreshtit përdoret edhe në raportet dhe eksportet
  që marrin ngjyrat nga `task_pause.py`. Daily Report merr intervalet nga
  `reports.py`. Kontrollo ekranin, printimin dhe Excel-in për datën e
  raportit, si edhe pamjen e ditës
  së ardhshme në Finance dhe Admin Tasks. Në PX Notes dhe PX JAV, një shënim
  me disa detyra shfaq numrin e detyrave në pauzë kur pauza vlen vetëm për
  një pjesë të tyre. Raportet 1H, M1/M2/M3 dhe M1/M2/M3 PIKAT, si edhe eksportet,
  përdorin paletën e printimit dhe paraqesin intervalin me etiketën e pauzës
  në seksionet ku ajo shfaqet. Kontrollo edhe intervalet e detyrave te
  PX Notes, PX JAV dhe Discord Task Deliveries.
  Kontrollo një ditë, disa ditë, heqjen para
  kohe dhe një pauzë të dytë, që ditët e pauzës së parë të mbeten të dukshme.
  Pauza që fillon sot heq simbolin e përgjegjësit duke ruajtur komentin dhe
  simbolet e kolegëve. Pauza e planifikuar ruan simbolin aktual dhe raportet
  e trajtojnë detyrën sipas intervalit. Për detyrat me disa përgjegjës në të njëjtin rresht,
  `task_reporting_choices.py` ruan heqjen si zgjedhje individuale. Paketa
  e PX Notes/PX JAV përdor kopjen e veçantë të përgjegjësit.
  Zgjedhësi 1H/R1 i raportit ditor fshihet gjatë pauzës. Sloti i ruajtur
  mbetet në plan. Kontrollo përjashtimin sipas datës në Realization,
  Weekly Planning Audit, Discord Task Deliveries, pyetjet M3 dhe tabelat
  e detyrave pa slot në M1/M3. Kontrollo zbehjen e tekstit në ekran,
  SHTYPI Sot/Nesër, 1H Reports, M1/M2/M3 dhe eksportet përkatëse.
  Pyetjet për detyrat në Discord 1H, M2 dhe M3 kontrollojnë pauzën për datën
  e raportit gjatë përzgjedhjes dhe para se të kërkojnë arsye ose koment.
  Provo raportimin personal dhe kartat e dërguara para aktivizimit të pauzës.
  Daily Report në My View dhe Department View, Finance, printimi
  Daily/All Today dhe eksportet ditore renditen aktive → në pauzë → DONE
  sipas datës së raportit. Renditja brenda secilit grup ruhet.
  Common View (ditore/javore, printim dhe Excel) dhe 1H SHTYPI Sot/Nesër
  mbledhin detyrat në pauzë te «PAUZË» për datën e raportit. Pauza ka
  përparësi ndaj WFE dhe ndarjes në slote. 1H Reports i përjashton këto
  detyra nga të gjitha slotet, përfshirë preview, email, eksportet dhe
  kopjen e SHTYPI që përfshihet në emailin ose preview-n e GA.
  Tabela e integruar e M3 merr rreshtin nga gjeneruesi i SHTYPI.
  M1 Start of Day dhe M2 After Break kanë pikën automatike «DET NE PAUZE»
  për datën e raportit. M3 End of Day përdor «N- DET NE PAUZE» për datën
  e ardhshme të punës. Kreu «DITË NË PAUZË» ndahet në dy rreshta në ekran,
  email, Word dhe PNG. Tabela e përbashkët shfaqet në ekran, email dhe
  eksporte. Numri përfshin të dy kufijtë e intervalit kalendarik.
  Në këto tri pika, komenti i pauzës ka kolonën «KOMENT». Shenja e pauzës
  dhe arsyeja shfaqen te «TITULLI». Kontrollo edhe draftet e ruajtura
  që kanë «Komenti:» në fund të titullit nga formati i mëparshëm.
  Krahasimi i planit ditor lexon grupin dhe slotin e planifikuar të detyrës.

- Kolona LLOJI në Daily Report të My View dhe në printimet përkatëse të
  Development, Graphic Design dhe Product Content shfaq `PRJK`, `FT` dhe
  `SYS`. Kontrollo gjerësinë dhe leximin në ekran, në Daily Task Report,
  në All Today Report dhe në tabelën javore të Development. Finance ka
  etiketat e veta. Eksporti Excel i Daily Report përdor formatimin e
  `backend/app/api/routers/exports.py`.

- Në My View, kolona STATUSI në Daily Report të Development, Graphic Design
  dhe Product Content, si dhe kolona përkatëse në tabelën Finance, përdorin
  zgjedhësin e përbashkët `DailyTaskStatusEditor` për detyrat e caktuara
  përdoruesit. Ruajtja përdor `PATCH /tasks/{id}`. Për WFC INT dërgohet ID-ja
  e konfirmuesit. Kur API-ja kërkon koment rezultati për DONE, komenti ruhet
  përmes `PATCH /tasks/{id}/comment` përpara riprovimit të mbylljes.
  Në Daily Report të Development, Graphic Design dhe Product Content,
  opsioni, statusi dhe shenja e pauzës shfaqen si «PAUZË».
  Menuja në këto tri pamje përdor paletën e statuseve të Weekly Planner.
  Finance përdor menunë e vet pa ngjyra për opsionet.
  Opsioni hap dialogun për ditët dhe komentin me të njëjtin kontroll
  të pauzës si te redaktimi i detyrës. Për një pauzë aktive, menuja lejon
  ndryshimin e ditëve ose heqjen e pauzës. Në Daily Report deleguar, pastrimi
  i simbolit individual përdor përgjegjësin e zgjedhur.
  Kontrollo edhe rihapjen, filtrat e statusit, printimin si tekst dhe
  rifreskimin e Common View, 1H SHTYPI Sot/Nesër, 1H Reports dhe M1/M2/M3.

- Përmbledhja e shpejtë përdoret si në Notetaker, ashtu edhe në Discord. Për
  takimet normale numërohen të pesë seksionet së bashku, me kufi 250 fjalë dhe
  me riprovim për shkurtim. Kontrollo përmbledhjet e reja, shënimet e plota në
  PX Notes dhe transkriptin. Përmbledhjet ekzistuese lexohen nga vlera e ruajtur.
  Regjistruesi 1H krijon përmbledhjen e Notetaker-it pas përfundimit të ruajtjes
  ekzistuese. Administratorët dhe menaxherët mund ta gjenerojnë për takime të
  ruajtura me transkript, përfshirë regjistrimet e pjesshme. Kontrollo që
  rigjenerimi të ndryshojë vetëm përmbledhjen e shpejtë, të mos dërgojë njoftim
  tjetër në Discord dhe të mos krijojë kopje në PX Notes.

- OAuth për MCP (asistentja e GA-së dhe Knowledge PX): kontrollo zbulimin OAuth,
  regjistrimin, ekranin `/oauth/consent`, miratimin, lëshimin e token-it me PKCE,
  rinovimin dhe revokimin. Testo ndarjen e scope-ve dhe të resource-ve, duke përfshirë
  endpoint-et e brendshme të verifikimit dhe listat e qasjes. Knowledge PX përdor
  vetëm identitetin dhe scope-in për lexim.

- Asistenti MCP i Diellza Veliut lexon takimet e Discord nga katalogu i Mira-s.
  Përmbledhja, shënimet dhe segmentet e transkriptit marrin korrigjime private
  sipas përdoruesit. Kontrollo një llogari tjetër dhe shfaqjen e origjinalit
  në Mira, PX Notes, Discord dhe raportet që lexojnë takimin burimor.
  Karta e shënimeve në ASISTENTI DV hap `/mira/shenime-private` me sesionin
  e PrimeFlow. Kontrollo kthimin pas hyrjes, kërkimin e takimit, krahasimin
  me origjinalin dhe rikthimin e tekstit privat.
- Në serverin `192.168.10.20`, Klasifikimet lexojnë klientët dhe
  `03_PLATFORMS` përmes `/departments/{id}/file-clients`. Kontrollo
  `DEVELOPMENT_CLIENTS_PATH` te `B:\01_PRIMEX\Files\10_ZHVILLIM\05_CLIENTS`
  dhe `PRODUCT_CLIENTS_PATH` te `B:\01_PRIMEX\Klientat\05_CLIENTS` për
  Product Content dhe Graphic Design. `CLIENTS_PATH_<kodi>` ka përparësi.
  Krahaso listat e kthyera, sepse gabimet e leximit japin listë bosh.
- Promptet dhe arkiva e Regjistrimeve përdorin `FILES_SERVER_STORAGE_ROOT`.
  Kontrollo edhe aliaset e shtigjeve historike, skedarët e arkivuar dhe
  `KNOWLEDGE_STRUCTURE_ROOT` bashkë me `structure_root` e `mirror_root`
  te `knowledge/config.json`. Verifiko të dy API-të, shërbimin Knowledge,
  konfigurimin e PM2 dhe nisjen pas deploy-it. File Access dhe zgjedhësi i
  dosjeve të prompteve përdorin veçmas `FILE_ACCESS_API_BASE_URL`. Kontrollo
  rrënjët, ID-të e dosjeve dhe lejet para kalimit të atij shërbimi.
- Propozimet e Knowledge PX vijnë nga Claude dhe shqyrtohen në Knowledge PX →
  Propozimet nga administratorët dhe menaxherët. Për vendimin, kontrollo versionin
  e shfaqur, refuzimin me koment, historikun dhe publikimin në bibliotekën e
  dokumenteve të Claude. Ky proces përdor një shërbim të brendshëm në të njëjtin
  host. Kategoritë Prompts, Definime, Rregullore dhe Trajnime ndajnë navigimin me
  Propozimet. Raportet dhe eksportet e PrimeFlow nuk lexojnë propozimet.
- Knowledge PX → Struktura u lejon menaxherëve dhe administratorëve të
  krijojnë dhe të riemërtojnë dosje bosh në rrënjën e konfiguruar, të hapin
  PDF, imazhe dhe tekst dhe të shkarkojnë skedarët origjinalë. Kontrollo kufijtë
  e shtigjeve, dosjet e rezervuara dhe lejet e leximit dhe shkrimit.
  Një dosje e re direkt nën `02_PROJECTS` ose `07_DEPARTMENTS` është njësi
  knowledge: emri është ID me shkronja të mëdha dhe krijohet bashkë me
  `00_START_HERE.txt` dhe dosjet standarde (`UNIT_FOLDERS` në
  `knowledge_structure.py`). Kur ndryshon ky model, kontrollo edhe destinacionet
  e Propozo knowledge, që shërbimi i Knowledge PX i lexon nga e njëjta pemë,
  dhe projektet/departamentet që duhen regjistruar në shërbim.
  Menaxherët dhe adminët shtojnë skedarë (deri 30 MB, kufiri i gateway-t) dhe i
  fshijnë; fshirja i zhvendos te dosja e fshehtë `.deleted` në rrënjë.
  `00_START_HERE.txt` dhe dosjet standarde të njësive mbrohen. Pema ka tri
  rrënjë: `00_PX_BASICS` (për të gjithë; edhe knowledge që dërgon GA shkon këtu),
  `02_PROJECTS/<PROJEKTI>` dhe `07_DEPARTMENTS/<DEP>`. Çdo njësi, edhe
  `00_PX_BASICS`, ka të njëjtat dosje: `01_DEFINIME` (DEF), `02_RREGULLORE` (RR),
  `03_CHECKLISTA` (CHK, edhe hapat e punës dhe KO1/KO2), `04_TRAJNIME` (TRJ),
  `05_PROMPTS` (PRM), `06_TEMPLATES` dhe `07_BURIME` (pa ID); VS/VL hapen brenda
  dosjes së llojit. Ish-dosjet `01_GA_KNOWLEDGE`, `03_CONTROL_STANDARDS`,
  `04_APPROVALS_AND_REGISTRY`, `05_TEST_CASES` dhe `KNOWLEDGE_GENERAL` u hoqën
  (kopje në `D:\PrimeFlowKnowledge\backup-structure-20261204`). Dosja private e GA-së
  nuk preket. Dosja në server është vetëm-lexim për përdoruesit; shkruan
  vetëm SYSTEM (PrimeFlow dhe shërbimi Knowledge).
- Propozimet e Knowledge PX ruajnë `proposed_by` (personi që e thotë AI-ja, se
  disa njerëz mund të përdorin një llogari ChatGPT) dhe `client_id` (ChatGPT,
  Claude). `with_people` në `knowledge_proposals.py` shton emrin e personit,
  llogarinë, kanalin dhe shqyrtuesin te Për shqyrtim, Propozimet e mia dhe
  detajet. Çdo propozim në pritje hap një PX Note `PRP:KNOWLEDGE <PROJEKTI OSE
  TEMA>: <TITULLI>` (`services/knowledge_proposal_notes.py`, çdo 2 minuta, pas
  dërgimit nga PrimeFlow dhe pas vendimit); shënimi mbyllet vetë pas vendimit,
  përveç kur është bërë detyrë. Këto shënime dalin në PX Notes, Excel-in e PX
  Notes dhe pikat e raporteve që lexojnë PX Notes të reja, por jo në faqen
  publike `watch/ga-notes`. Ndryshimet e dokumenteve dhe ridërgimet shfaqen anë
  për anë (`lib/text-diff.ts`, `knowledge-diff.tsx`).
- Çdo dokument Knowledge ka lloj dhe ID: `DEF`, `RR`, `CHK`, `TRJ`, `PRM`
  (`lib/knowledge-doc-types.ts`; ish-`UDH` u bë `CHK` me numra të rinj) dhe ID
  `NIVELI-LLOJI-NNN` (p.sh. `PX-DEF-003`, `GD-CHK-012`). Lloji vendos edhe dosjen:
  shërbimi e publikon propozimin e miratuar te dosja e llojit të njësisë
  (`proposal_directory`, `typed_target`), ndaj Propozo knowledge nuk pyet më për
  dosje (`knowledgeFolder` tregon destinacionin). Numrin e jep shërbimi Knowledge (tabela
  `knowledge_ids` në `proposals.sqlite3`) kur miratohet propozimi; një ndryshim
  e ruan numrin, dhe numrat nuk ripërdoren. Dokumentet ekzistuese u numëruan sipas
  datës nga `knowledge-ids.json` pranë `config.json` (`proposals.id_baseline`).
  Lloji kërkohet te `propose_change` (connector), te Propozo knowledge dhe del te:
  Për shqyrtim, Propozimet e mia, detajet, Knowledge, Dosjet e
  serverit (`/knowledge/proposals/ids`, për çdo përdorues) dhe titulli i PX Note `PRP:KNOWLEDGE <PX OSE PROJEKTI>: <KODI> <TITULLI>`.
- Kopja në Files e një propozimi të miratuar quhet `ID TITULLI.md`: fillon me tekstin
  dhe poshtë ka "Të dhënat e dokumentit" (ID, versioni, kush e propozoi dhe kush e
  miratoi me datë e orë, ndryshimi i fundit dhe çdo ndryshim i mëparshëm) dhe
  "Nga propozimi" (rreshtat `**Burimi:**`, `**Data:**` … nën titull; shërbimi
  Knowledge, `file_header`, `split_details`, `files_text`; ndryshimet e miratuara e
  rifreskojnë skedarin, kopjet me renditjen e vjetër kthehen në nisje). Emrat i dërgon
  PrimeFlow te vendimi (`reviewer_name`, `proposer_name`). Faqja Knowledge e
  tregon njësoj: teksti sipër, të dhënat poshtë (`history` te
  `/knowledge/intake/library/document`, `lib/knowledge-document.ts`). Dokumentet e importuara (Word/PDF) nuk
  ndryshohen; aty del vetëm data e importit.
- Faqja Knowledge PX bashkon Knowledge (ish-Knowledge i miratuar, ish-Biblioteka), Propozo knowledge, propozimet e
  autorit dhe pamjet e menaxhimit. Çdo përdorues aktiv i PrimeFlow lexon
  Knowledge-in e PX-it, të çdo projekti dhe departamenti: Knowledge,
  Burimet e përbashkëta (gjithë pema `00_PX_BASICS`, `02_PROJECTS`,
  `07_DEPARTMENTS`, vetëm lexim) dhe konektori Knowledge (OAuth pa listë
  email-esh; shërbimi Knowledge jep qasjen me hyrjen `"*"` në `access.json`).
  Personi që e propozoi një dokument mund ta miratojë edhe vetë. Propozo knowledge dërgon draftet me burime për shqyrtim; dosja
  vendoset nga lloji. Pas miratimit,
  drafti dhe skedarët burimorë të ngarkimit ruhen në të njëjtën nëndosje private.
  Për shqyrtim dhe Propozimet e mia tregojnë emrin e skedarit në Files (`files_path`
  nga shërbimi; para miratimit pa ID), jo shtegun e brendshëm të propozimit.
  Kontrollo lejen e autorit në projekt, skedarët PDF/DOCX/XLSX, burimet
  në draft, dosjen e llojit, shkarkimin e origjinaleve nga shqyrtuesi
  dhe leximin përmes connector-it pas miratimit. Raportet dhe eksportet
  nuk përdorin këtë API.
- Asistentja e GA-së (MCP, `docs/mcp-assistant.md`): `app/services/ga_assistant.py` përsërit
  në Python rregullat e tabelës së parë të **Admin Tasks** (GA TASKS / BZ ME GA TASKS,
  `koha_bz`, dita e planifikuar), të **GA Time Table** për takimet (externe + interne manuale,
  Mbajtur/Anuluar) dhe të **M1 “FIZIKISHT ME GA?”** për simbolin `F`. Kur ndryshon ndonjë nga
  këto rregulla, kontrollo edhe `ga_agenda`, `ga_leftovers`, `ga_untimed_today` dhe testet
  `tests/test_ga_assistant*.py`. Identiteti i GA-së lexohet vetëm nga
  `app/services/ga_identity.py` (`GA_USER_EMAIL` / `GA_USERNAME`); mos shto konstante të reja
  `GA_EMAIL` / `GA_USERNAME` nëpër module.
  Opsioni `include_client_urgent` në `ga_agenda` dhe `GET /api/ga-assistant/agenda`
  shton `CLIENT_URGENT` në të njëjtin lexim, edhe kur detyra nuk ka GA ose F.
  Eksportet e Time Table, raportet, `ga_leftovers` dhe `ga_untimed_today` përdorin
  përzgjedhjen standarde. Kontrollo shenjat e kombinuara, slotin dhe detyrat pa orë.
  Taskat e GA-së nga PrimeFlow, përfshirë ato të krijuara nga Claude, lexohen
  nga i njëjti burim si agjenda. Dita e planifikuar, ora e taskut ose ora e
  vendosur nga Asistentja GA përcaktojnë qelizën. Taskat pa orë përdorin
  rreshtin pa orë. Kontrollo ekranin, printimin e NEWS-PX, `ga-time.xlsx`,
  tabelat 1H në HTML dhe PNG dhe mjetin `ga_time_table` të Claude.
  Agjenda lexon edhe **iPhone Sync** të GA Time Table (formati `REMINDER HH:MM: titulli` i
  `app/services/ga_icloud_sync.py` dhe dritarja sot−7 e Shortcut-it): kur ndryshon formati ose
  dritarja, ndrysho edhe `parse_reminder_content` / `IPHONE_SYNC_LOOKBACK_DAYS`.
  Importi zëvendëson hyrjet e Calendar dhe Reminders të lidhjes brenda të
  njëjtit interval. Kur zgjerohet dritarja e Shortcut-it, kontrollo që të dyja
  listat të mbulojnë intervalin dhe verifiko hyrjet e importuara në eksportin
  `ga-time.xlsx` dhe në tabelën GA të emailit 1H (HTML dhe PNG).
  Calendar dhe Reminders importohen edhe në fundjavë. GA Time Table në
  pamjen javore, printimi dhe Excel-i javor, tabelat 1H HTML dhe PNG dhe
  bashkëngjitja GA e M3 shfaqin kolonat H–P. Kontrollo printimin ditor të
  NEWS-PX dhe eksportin me një datë të zgjedhur. Kontrollo që `ga_agenda`,
  `ga_leftovers` dhe `ga_time_table` vazhdojnë të kthejnë Reminders e fundjavës
  me dhe pa orë.
  Hyrjet e importuara të Calendar shfaqen në tabelë gjatë ditëve të punës.
  Importi ruan `is_completed` për Reminders. GA Time Table dhe printimi ditor
  që përdor PDF-ja e NEWS-PX shfaqin `✓ Done`. Eksporti `ga-time.xlsx`,
  bashkëngjitjet GA të 1H dhe agjenda e Asistentes GA i përjashtojnë hyrjet e
  kryera. Verifiko të dyja gjendjet pas një sinkronizimi të përsëritur.
  `ga_item_done` vendos kërkesën e kryerjes së një `tt:` në pritje deri te
  konfirmimi i Shortcut-it. Verifiko që `ga_agenda` e shfaq në pritje dhe
  listat e punës së hapur e përjashtojnë. Hyrjet në pritje dhe të konfirmuara
  ruhen gjatë një importi të përsëritur. Pas konfirmimit, tabela ditore
  dhe eksportet lexojnë `is_completed` si për kryerjet nga iPhone.

- iPhone Notes të GA-së: Shortcut-i përdor token-in e çiftimit të Reminders
  te `/api/ga/iphone-notes/sync`. Shënimet ruhen në skemën private
  `ga_iphone_notes` dhe lexohen nga mjeti MCP `ga_iphone_notes` me identitetin e
  GA-së. Kontrollo token-in e revokuar, llogaritë e tjera ADMIN dhe STAFF,
  snapshot-in bosh, rikthimin e shënimit dhe ruajtjen e statusit pas importit.
  GA Time Table, PX Notes, Common View, raportet dhe eksportet përdorin
  burimet e tyre ekzistuese.

- M1 dhe M2: kur leximi i Discord vonohet, shfaq mesazhet e verifikuara me orën
  e leximit të fundit. Një lexim i mëvonshëm mund të plotësojë tabelën brenda
  kufirit të gjenerimit. Kontrollo faqet, preview dhe emailin për të dy raportet.

- Claude Artifact lexon përmendjet direkte të GA-së përmes `ga_discord_mentions_feed`
  dhe `/api/ga-assistant/discord/mentions/feed`. Burimi është `ga_discord_mentions`,
  të cilin e lexojnë edhe agjenda e GA-së dhe mjeti ekzistues `ga_discord_mentions`.
  Filtri i listës së Artifact-it përdor `DISCORD_GA_REPLIES_CHANNEL_ID`, të njëjtin
  konfigurim kanali që përdorin rrjedhat e përgjigjeve dhe reagimeve të GA në M1/M2.
  Kur ndryshon ID-ja e kanalit, kontrollo burimin në të tria paraqitjet. Për listën
  e Artifact-it kontrollo mention-et direkte, përjashtimin e kanaleve të tjera,
  faqëzimin dhe rifreskimin pas shtimit ose heqjes së një reagimi.
  Lista shfaq emrat e bashkëngjitjeve nga `ga_discord_mentions`. Hapja nga
  Artifact-i përdor `ga_discord_mention_attachments` dhe botin e përmendjeve
  për të kërkuar linket e përkohshme nga Discord. Kontrollo hapjen nga një
  përmendje direkte dhe refuzimin për burimet jashtë listës së kanalit.
  `ga_discord_attachment_content` përdor të njëjtin verifikim për të shkarkuar
  skedarin nga CDN-ja e Discord-it dhe për ta kthyer si tabelë, tekst ose imazh
  MCP. Kontrollo emrin e saktë, ID-të e kontekstit dhe kufizimet e skedarëve.
  Arkivi `ga_discord_channel_messages` furnizon `context` në të dy mjetet e
  përmendjeve. `author_id` vjen nga ID-ja e autorit në Discord, si tekst,
  në përmendje dhe në çdo mesazh të kontekstit. Kontrollo kanalin dhe thread-et publike, dritaren dyminutëshe
  për autorin, reply-n origjinal, reagimet dhe skedarët për çdo ID të lidhur.
  Agjenda e GA-së vazhdon të lexojë tabelën e përmendjeve dhe M1/M2 përdorin
  evidencën e tyre për përgjigjet dhe reagimet.
  Shkrimet nga Artifact-i kalojnë te `ga_discord_reply` / `ga_discord_react`
  dhe përdorin identitetin e botit të përmendjeve. `mention_author=true` te
  reply lejon vetëm përmendjen e autorit të verifikuar të mesazhit. Kontrollo
  përmendjen ekzistuese në fillim dhe përgjigjen pa njoftime. Kontrollo autorizimin si GA,
  ID-të e kontekstit, lidhjen e reply-t te përmendja, heqjen e reagimit të
  botit dhe që ai reagim të mos numërohet si aprovim i një kolegu.
  Në feed-in e ASIST GA – DET GA, `ga_replied` lexon përgjigjet e arkivuara të
  GA-së në kanal ose në thread-et publike të lidhura dhe përgjigjet nga
  veprimi i audituar i PrimeFlow.
  `ga_reacted` lexon reagimet aktive të GA-së dhe botit të përmendjeve.
  Emrat te `others_reacted_before_ga` kërkojnë që shtimi i reagimit aktiv të
  kolegut të jetë parë para reagimit të parë aktiv të GA-së ose botit në të
  njëjtin sesion të botit. Kontrollo shtimin, heqjen, pastrimin dhe lidhjen
  pas ndërprerjes. `others_reacted_before_ga_known` është false kur mungon
  evidenca për renditjen, përfshirë reagimet historike të lexuara vetëm me REST
  dhe mesazhet që kanë reagime të stafit por presin një reagim të GA-së.

- M2: **DT WFE** është një tabelë automatike. Kontrollo që draftet e vjetra dhe
  importi nga Common View të mos krijojnë kopje në grupin manual të M2.

- M3 PIKAT PER RAP: **NËNNGARKESË NESER?** merr stafin nga caktimet kryesore dhe
  shtesë të detyrave aktive që përmbajnë `NËNNGARKESË` në rreshtin e titullit
  për datën e raportit. Kontrollo titujt me tekst para dhe pas fjalës.
  Kontrollo faqen, pamjen paraprake, emailin dhe bashkëngjitjet HTML, Word dhe PNG.

- Development > Meetings, “Pikat e diskutimit (Zhvillim M1, M2, M3)”: tab-i
  **NT** pas M3 mban pikat e takimit të së premtes TAK INT NEW TESTINGS/ZHV
  (16:00). Pikat janë në të njëjtën checklistë (`development_internal_meetings`)
  me `day = "NT"`, shtohen dhe redaktohen si M1/M2/M3 dhe nuk kanë raport
  automatik. Pikat fillestare vijnë një herë nga migrimi 0245 dhe nga
  `INTERNAL_MEETING.slots.NT` për checklistë të re. Të premten 16:00–18:00 tab-i
  hapet vetë te NT. Kontrollo edhe Export Excel (seksioni NT pas M3, vetëm për
  Development) dhe ndryshimin e orës ose ditës së takimit te Meetings.

- M3: **DET DONE TE HV** përdor kalimin në DONE të regjistruar nga Haxhere
  Spahiu gjatë datës së raportit. Përfshin detyrat sistemore dhe të zakonshme.
  Kolona GA shfaq ASSIGNED GA për caktimin në detyrë (edhe në kopjen e lidhur me të njëjtin
  grup) dhe BZ ME GA nga pjesëmarrësit e detyrës ose shabllonit sistemor.
  Vlerat lexohen kur gjenerohet drafti. Draftet e mëparshme e marrin kolonën
  gjatë rigjenerimit.
  Kontrollo gjenerimin e M3, pamjen paraprake, email-in dhe eksportet Word/PNG.

- M3: Tabela **DET 08:00** te pika e detyrave të nesërme ngjyros rreshtat
  sipas statusit në ekran, preview, email dhe bashkëngjitjet Word/PNG.

- M3: **A JEMI BRENDA MESATARES ME PROJEKTE?**, **PIKAT E DITES** dhe
  **(GA) ZHV: TIKETAT E STD?** përjashtohen nga draftet e
  ruajtura, rigjenerimi dhe importi i pyetjeve manuale. Kontrollo gjithashtu
  faqen M3, preview, emailin dhe bashkëngjitjet.

- M3 End of Day: **SHIKO DET ME SIMBOLE OSE KOMENTE NE 1H SHTYPI NESER** përdor të dhënat,
  renditjen dhe tabelën e detyrave të SHTYPI Tomorrow për ditën tjetër të punës.
  Hapja dhe rifreskimi i raportit të sotëm marrin tabelën aktuale. Faqja krijon
  draftin e sotëm kur mungon. Raportet historike përdorin tabelën e ruajtur.
  Pamja e plotë përfshin edhe detyrat me koment pa simbol. Fshehja e tabelës dhe
  zgjedhja e simboleve në faqen M3 veprojnë vetëm në pamjen e faqes.
  Kontrollo filtrin për të gjitha simbolet, faqen M3, preview, emailin, Word dhe PNG.

- M2 Post-Break: **DET TE SHTYERA TE HV ME GA** lexon ndryshimet e auditit
  që HV ka bërë në START ose DUE DATE gjatë datës së raportit. Përfshin
  detyrat e caktuara HV-së ku GA është te BZ ME ose te përgjegjësit.
  Përdor formatin e M3 me tabelat SHTYER START DHE DUE DATE dhe SHTYER START
  OSE DUE DATE, kolonat NGA/NE dhe arsyen/komentin nga auditi. Kontrollo
  secilin rast, datat e stivuara dhe ngjyrat e statusit.
  Kontrollo draftin, preview, emailin manual dhe automatik, Word dhe PNG.
  M2 PIKAT, M3 dhe Realization përdorin përzgjedhjet e tyre.

- M1 PIKAT PËR RAP, pika 5: tabela **TË KRIJUARA SOT ME START DATE NË DITË
  TJETËR** përjashton detyrat e sistemit, përfshirë ato pa Start Date.
  API-ja e raportit zbaton filtrin edhe për raportet e ruajtura. Kontrollo
  numëruesin në faqe, preview, emailin dhe eksportet HTML, Text, Word, PNG
  dhe Excel. Tabela **TË KRIJUARA SOT ME START DATE SOT** përfshin edhe
  detyrat e sistemit.

- M2: **PROJEKTET: ATO QE KEMI PUNU DHE SKEMI PUNU** shfaq PO/JO për VS,
  VL dhe TT sipas kodeve në titujt e detyrave të caktuara stafit PCM.
  TT kërkon një detyrë të lidhur me projekt (`project_id`). VS dhe VL
  llogarisin edhe detyrat pa projekt. Nga raportet e ruajtura hiqet
  rreshti MST dhe ruhen vlerat e VS, VL dhe TT.
  Data e raportit duhet të bjerë brenda Start Date–Due Date. Kontrollo caktimet
  kryesore dhe shtesë, rigjenerimin, preview, emailin dhe bashkëngjitjet e M2.

- M2: **A JEMI BRENDA PLANIT ME PROJEKTE/DIZAJN?** dhe **PIKAT E BORDIT/DISKUTO
  APLIKANTAT** përjashtohen nga draftet e ruajtura, rigjenerimi dhe importi nga
  Common View. Kontrollo faqen M2, preview, emailin dhe bashkëngjitjet.

- M1: **FIZIKISHT ME GA?** përdor detyrat aktive me simbolin `F` dhe
  **A KA PYTJE/SQARIME ME KA/GENTIN** ato me `KA` ose `GENT`. Të dyja pikat
  pranojnë simbolet e kombinuara dhe përdorin intervalin Start Date–Due Date
  që mbulon datën lokale të raportit, sipas rregullit të Common View për
  planifikimin. Kopjet e lidhura me të njëjtën bashkësi
  simbolesh shfaqen në një rresht me përgjegjësit përkatës pas filtrit të
  mungesave. Kur janë disa përgjegjës, kolona KUSH i ndan me `/` dhe faqja M1
  e thekson vijën ndarëse. Kontrollo numrin e rreshtave dhe kolonën KUSH.
  Ruajtja e titullit, marrësve ose pyetjeve të tjera mban tabelat e simboleve
  që faqja ka rifreskuar, edhe nëse përgjigjja e ruajtjes kthen kopjen e vjetër.
  Generate dhe dërgimi automatik i M1 ruajnë identifikuesit e tabelave të
  gjeneruara dhe bashkojnë përgjigjet manuale nga drafti ekzistues.
  Të dyja pikat renditen pas përgjigjeve dhe reagimeve të GA nga Discord.
  Kontrollo gjenerimin, rifreskimin e draftit, preview, emailin manual dhe
  automatik dhe bashkëngjitjet Word/PNG. Titulli nga TAK BORD/GA ose nga një
  pyetje manuale e ruajtur nuk shtohet për herë të dytë në M1. Common View,
  M1 PIKAT PER RAP, M2 dhe M3 përdorin rrjedhat e tyre.

- M1 dhe M2: **(GA) A KA REACTION NGA GA TEK DETYRAT NGA STAFI PER GA?** vjen pas komenteve të GA dhe
  përdor të njëjtin kanal Discord, të njëjtin interval dhe të njëjtën kohë
  gjenerimi si komentet e raportit përkatës. Boti ruan kohën kur merr
  reagimin e GA ndaj një mesazhi nga stafi me lidhje aktive Discord.
  AUTORI shfaq inicialet. Kolona SKEDARËT hap miniaturat dhe pamjen e plotë
  në M1/M2 përmes mesazhit të reaguar, edhe në thread publik. Preview dhe
  emaili HTML lidhin mesazhin në Discord, ndërsa Word/PNG tregojnë numrin.
  Reagimet e vjetra marrin lidhjen kur snapshot-i i Discord-it ruan mesazhin
  dhe të dhënat e bashkëngjitjeve. API-ja pranon vetëm mesazhe me reagim
  brenda intervalit të atij raporti.
  Kontrollo reagimet ndaj mesazheve ekzistuese, kufirin e së premtes për M1
  të së hënës, kufirin 08:00 për M2, preview, emailin dhe Word/PNG.
  Hapja e draftit, preview dhe dërgimi manual rilexojnë reagimet e draftit
  deri në orën fillestare të gjenerimit, edhe kur boti i ka ruajtur me vonesë.
  Për draftet e vjetra të M2 pa orë gjenerimi, përgjigjet dhe reagimet
  rilexohen me të njëjtën orë kontrolli. Raportet e dërguara pa orë
  gjenerimi përdorin orën e dërgimit kur rikuperojnë reagimet.
  Një server raportimi pa ID të serverit Discord lexon evidencën e ruajtur
  nga kanali i konfiguruar. Raportet e dërguara me evidencë të padisponueshme
  mund ta shfaqin tabelën e rikuperuar me kufirin e gjenerimit të ruajtur.
  Reagimet historike pa orë të regjistruar nuk mund të futen në interval.
  M3 dhe sinkronizimi i reagimeve për përmendjet e GA kanë rrjedha të veçanta.

- M1 PIKAT PËR RAP, pika 3 **DETYRAT E SHTYRA** shfaq tabelat e shtyrjeve
  me arsyen dhe komentin e secilës detyrë. Pyetja dhe komenti i përgjithshëm
  për ndryshimin e planit nuk shfaqen në faqe, preview, email ose eksporte.

- M1: **GA/HV/DV TASKS** lexon përgjigjet e Discord-it nga
  `discord_m3_questions` me llojin `tomorrow_task`, sipas ID-së së detyrës,
  personit dhe datës së synuar. Për tabelën HV vlejnë personat e caktuar te
  detyrat e Finance. Kontrollo PO, JO, shtyrjen, komentin pa përgjigje dhe
  konfirmimin përmbledhës që plotëson përgjigjet individuale. Një detyrë
  e hapur e zhvendosur pas përgjigjes JO mbetet në raportin e datës së synuar.
  Ndryshimet manuale ruhen
  për secilën fushë në draftin e M1 dhe kanë përparësi mbi Discord-in.
  Te **Vazhdon?**, qeliza PO është e gjelbër, JO e kuqe dhe përgjigjja
  bosh ruan ngjyrën e rreshtit në ekran, email, Word dhe PNG.
  Në faqen M1 simboli zgjidhet direkt në qelizë dhe komenti ruhet
  kur fusha humb fokusin. Numri i rreshtit lidh kontrollin me ID-në e detyrës
  edhe kur filtri i mungesave heq rreshta nga tabela.
  Kontrollo rifreskimin, rigjenerimin, preview, emailin manual dhe automatik,
  Word/PNG dhe tekstin. M2, M3, Common View dhe 1H përdorin tabela të veçanta.
  Vetëm nën-tabela **GA TASKS** shton kolonën **BZ ME**, duke ndjekur rregullin
  e Admin Tasks për inicialet e ekzekutuesve. Përfshihen caktimet e detyrës
  dhe të shabllonit sistemor, duke përjashtuar personat e caktuar për koordinim.
  Kontrollo që inicialet të përdoren edhe në preview, email, tekst dhe Word/PNG.
  Tabela **BZ ME GA** te pika e takimeve përdor rrjedhën e saj.
  Në M2, **GA MBYLLJA E DET** përdor të njëjtin burim për kolonën **BZ ME**
  në çdo tabelë statusi. Kontrollo gjenerimin, preview, emailin dhe Word/PNG.
  Tabela HV dhe bashkëngjitja e 1H Reports përdorin paraqitjen e tyre.
  Pyetja **A prishet plani për sot?** ruhet për secilën tabelë HV, DV dhe GA
  dhe shfaqet edhe në preview, email dhe bashkëngjitjet e M1.
  Te pika 7 **GA/HV/DV TASKS** e M1 PIKAT PËR RAP, tabelat përdorin gjeneruesin,
  filtrat dhe kolonat e M1 Start of Day për datën e raportit, bashkë me
  përgjigjet e ruajtura në draft. Të dyja faqet përdorin të njëjtat fusha dhe
  ruajnë te drafti M1 i datës përmes të njëjtës API. Komenti ruhet kur fusha
  humb fokusin. Preview, emaili dhe eksportet lexojnë përgjigjet e ruajtura.
  MCP `get_morning_report` lexon të njëjtat tabela përmes
  `GET /api/morning-report/task-feedback?report_date=YYYY-MM-DD`.
  M1/M2/M3, PIKAT dhe End Week BZ ruajnë rreshtat kur inicialet nuk e
  identifikojnë njëzëri personin në mungesë. Kontrollo `HS` për Haxhere
  Spahiun kur mungon Haris Shaqiri (`HSH`). Kur drafti i arkivuar i M1 i ka
  ende rreshtat HV në snapshot, tabela i rikthen nga aty.
  M3 End of Day shfaq N- DET HV si pikë më vete, pas detyrave personale
  për GA. Draftet me titullin e vjetër HV TASKS PËR NESËR e shfaqin me emrin e ri.
  Përfshin detyrat e hapura të Haxhere Spahiut, si përgjegjëse ose te BZ ME,
  kur Start–Due mbulon ditën e ardhshme të punës ose afati ka kaluar deri
  atë ditë. Përfshin Fast Tasks, System Tasks dhe projekte, AM dhe PM,
  edhe kur GA është bashkëpërgjegjës ose te BZ ME. BZ lexohet nga detyra
  dhe shablloni sistemor. Finance → Nesër dhe Discord përdorin listën e tyre.
  Kolona GA përdor të njëjtat etiketa si DET DONE TE HV. ASSIGNED GA vlen
  edhe për kopjet e lidhura. Kur vlejnë të dyja rolet, shfaqen të dyja.
  Komenti lidhet sipas ID-së së detyrës me M1 dhe planin për nesër.
  Komenti ditor lexohet nga Daily Report për Haxherën. KOMENT redaktohet në
  qelizë dhe ruhet te drafti sipas ID-së së detyrës. Vlera manuale ka
  përparësi gjatë rigjenerimit dhe dërgimit automatik.
  Kontrollo ekranin e M3, preview, emailin dhe eksportet Word/PNG/Text.
  Për M1 historik të dërguar përdoren rreshtat e ruajtur në draft. Për draftet
  e vjetra, numri dhe kolonat shtesë lexohen nga trupi i tabelës së ruajtur.
  `PATCH` në të njëjtën rrugë ruan të njëjtat fusha për llogarinë GA.
  Drafti ruan autorin dhe kohën e redaktimeve manuale të reja për secilin
  rresht. Kur mungon ky informacion për një redaktim të vjetër, API-ja kthen `null`.
  Pas saj vijnë pika 8 për dorëzim M2 dhe pika 9 për riorganizim.
  Kontrollo renditjen, kolonën BZ ME te GA, përgjigjet për planin dhe
  vazhdimin, preview, emailin dhe eksportet Word, PNG dhe Excel.

- Në tabelën **Finance Tasks**, filtri i datave përfshin çdo detyrë që
  mbivendoset me intervalin e zgjedhur, përfshirë kufijtë. Një datë e vetme
  kontrollon atë ditë. Filtri **People** përfshin përgjegjësit dhe personat
  e BZ. Për detyrat sistemore, personat dhe ora e BZ lexohen edhe nga
  shablloni. Kontrollo detyrat e një departamenti tjetër ku një punonjës
  Finance merr pjesë vetëm në BZ. Excel përdor rreshtat e filtruar dhe
  kolonat BZ ME, KOHA BZ dhe përgjegjësit.
  Kolona BZ ME paraqet inicialet në Finance dhe Excel.
  Kur **People** ka një person të zgjedhur, tabela dhe Excel-i i japin
  përparësi instancës së caktuar atij personi në Finance. Fshehin kopjet e
  të njëjtit shabllon dhe të së njëjtës datë-orë përsëritjeje të caktuara
  personave të tjerë në departamente të tjera. Në **All people** ky rregull
  vazhdon të zbatohet për përdoruesen Haxhere. Kontrollo nga llogaria e saj
  dhe nga një llogari tjetër me filtrin e Haxheres, me kopjen e Olsës në
  Product Content dhe me një detyrë ku Haxherja merr pjesë vetëm në BZ.
  Pas **Done**, Finance rifreskon Daily Report kur shfaqet pamja personale.
  Kontrollo që rreshti i mbyllur të dalë te **Show done** edhe në My View.
  Eksporti Excel i Finance vendos **USER** menjëherë pas **BZ ME**. **Admin Tasks**
  përdor të njëjtën API për Excel dhe e ka kolonën **USER** në fund.
  Të dy eksportet ruajnë rreshtat dhe renditjen e pamjes përkatëse, përfshirë
  Finance My View. Kontrollo numrin e rreshtave dhe inicialet në USER dhe
  BZ ME kur një përgjegjës ka mungesë ose pushim gjithëditor.
  Kolona Asg dhe Excel përfshijnë përgjegjësit e kopjeve aktive të lidhura
  në `/tasks?include_shared_assignees=true`. Filtrat dhe redaktimi përdorin
  caktimet e rreshtit përkatës, ndërsa BZ ME përdor pjesëmarrësit e BZ.

- Excel i **Open Tasks** shfaq **ASSIGNEES TË TJERË** menjëherë pas **BZ ME**,
  nga caktimet e rreshtit dhe kopjeve aktive të lidhura, duke përjashtuar
  personin e filtruar ose përgjegjësin kryesor. **BZ ME** bashkon inicialet
  nga detyra dhe shablloni sistemor. Kontrollo shkarkimin nga Open Tasks dhe
  MCP, si dhe importin e planifikimit me kolonat ekzistuese dhe TASK ID.
  Dërgesa për Ganën në Discord te `#det-nga-stafi-per-ga` çdo të enjte në
  12:15 përdor të njëjtin gjenerues me lejet e llogarisë GA dhe filtrat
  standard. Planifikuesi provon sërish në 12:20 dhe 12:30 kur dërgesa nuk
  është konfirmuar. Kontrollo bashkëngjitjen Excel në Discord dhe statusin e
  dërgesës në historikun e raporteve.

- Pamja **Nesër** te **Finance** për HV dhe **Admin Tasks** për GA përdor
  një buton të veçantë. Admin mund të redaktojë planin e HV kur zgjedh
  Haxhere Spahiun te **People**. Auditimi regjistron Admin-in si autor.
  Te **Admin Tasks**, përdoruesit e kyçur mund ta lexojnë planin e GA.
  GA dhe Admin mund të ruajnë përgjigjet e GA. Auditimi regjistron Admin-in
  si autor kur redakton në emër të GA.
  Butoni **Nesër** është pas **Sot** te **ALL TASKS**, edhe në ekran të ngushtë.
  Tabela e GA përdor kolonat e planifikimit të **ALL TASKS** dhe fushën
  **Koment** për datën e ardhshme të punës.
  Printimi dhe eksporti i **ALL TASKS** janë aktivë në pamjet e tjera të tabelës.
  Lista përdor përzgjedhjen e Discord-it për ditën e ardhshme të punës. API-ja pranon vetëm
  detyrat e caktuara te llogaria e kyçur dhe ruan përgjigjen sipas detyrës,
  përdoruesit dhe datës te `task_plan_feedback` (migrimi `0196_task_plan_feedback`).
  Kontrollo edhe fundjavën, detyrat e përbashkëta dhe ndryshimin e datës gjatë
  redaktimit. M1 i bashkon me përgjigjet nga Discord-i dhe ruan përparësinë e
  korrigjimit manual në M1. Excel i Finance dhe printimi i Admin Tasks përdorin pamjet e tyre.

- M1: **PIKAT E DITES SOT** dhe **EP: A ESHTE LESHUAR MIRA? (PARA TAK 1-2 MIN)**
  hiqen gjatë leximit të raporteve të ruajtura dhe përjashtohen nga pyetjet e
  importuara nga TAK BORD/GA dhe nga pyetjet manuale
  të ruajtura. Kontrollo faqen, preview, emailin dhe bashkëngjitjet e M1.

- M1 dhe M2: pyetja **A ka reply nga GA tek detyrat nga stafi për GA?** përdor
  evidencën ditore `discord_ga_reply_snapshots` nga kanali Discord
  `1572160944358953042`, përmes `discord_ga_replies.py` në bot dhe shërbimit
  përkatës të API-së. `DISCORD_GA_ADDITIONAL_REPLY_USER_ID` shton një autor GA
  për përgjigjet, komentet dhe skedarët në M1/M2. Lidhja primare verifikon
  evidencën e ditës, ndërsa reagimet përdorin identitetin primar.
  M1 nis nga 16:30 e ditës së kaluar. Të hënën nis nga
  e premtja në 16:30 dhe përfshin fundjavën. M2 nis nga 08:00 e datës së
  raportit. Kufiri i fundit është momenti i gjenerimit,
  sipas orës së raportit. Kur leximi i Discord-it ende nuk mbulon atë orë,
  hapja e draftit, preview dhe dërgimi manual e provojnë sërish me të njëjtin
  kufi. Tabelat e vjetra bosh të drafteve rikontrollohen po njësoj.
  Një tabelë e ruajtur bosh të hënën me rregullin e vjetër rilexohet me orën e
  gjenerimit fillestar, edhe kur raporti është dërguar.
  Evidenca prej 30 ditësh jep edhe kontekstin e mesazhit origjinal. Çdo rresht
  shfaq tekstin e GA, inicialet e autorit dhe fjalinë e parë të mesazhit të cilit
  iu përgjigj. URL-të hiqen nga teksti i komenteve. Komentet e pavarura brenda
  intervalit plotësojnë kolonën e përgjigjes. M1/M2 shfaqin datën dhe orën e
  postimit sipas zonës së raportit. Qeliza SKEDARËT lexon skedarët e mesazhit
  në Discord kur hapet nga faqja. M1/M2 (përgjigje, reagime dhe Email preview),
  1H Reports, Discord Task Deliveries dhe dorëzimet në M1/M2/M3 PIKAT përdorin
  të njëjtën pamje paraprake në PrimeFlow. Fotot, audio/video, PDF, teksti nga
  DOCX/TXT dhe tabelat Excel/CSV hapen brenda raportit. Formatet e tjera mund të
  hapen nga lidhja e nënshkruar. Kontrollo mesazhin dhe skedarin e gabuar,
  lidhjet e skaduara, skedarët e arkivuar dhe kthimin te raporti pas mbylljes.
  Backend-i që shërben faqen kërkon `DISCORD_BOT_TOKEN` dhe qasje në kanalin
  e mesazhit. Kur token-i mungon, faqja e tregon dhe ofron lidhjen te Discord. Burimi ruan
  numrin e skedarëve dhe identifikuesit e mesazhit, ndërsa URL-të e përkohshme të
  skedarëve merren me kërkesë. Emaili HTML lidh mesazhin në Discord dhe
  Word/PNG shfaqin numrin e skedarëve. Raportet e ruajtura
  plotësohen nga evidenca e datës kur rreshti përputhet në mënyrë unike.
  Kur burimi konfirmon se s’ka mesazhe të GA-së në interval, tabela shfaq
  `Asnjë reply`. Raportet me komente, përgjigje ose skedarë të GA-së e heqin
  atë rresht edhe kur janë ruajtur më herët. Kontrollo
  gjenerimin, grupin Auto-filled në M1 dhe M2,
  rifreskimin, preview, emailin manual/automatik dhe Word/PNG/Text të secilit
  raport. Dështimet/lejet e pamjaftueshme, identiteti GA i revokuar, kufijtë e
  leximit dhe burimi i vjetruar duhen dalluar nga mungesa e përgjigjeve.
  Për raportet e ruajtura në formatin e vjetër, teksti merret vetëm për ID-të
  e përgjigjeve të referuara dhe nga evidenca e datës së raportit. Nëse
  raporti ka ruajtur gjendjen e padisponueshme, kontrollo rikuperimin nga
  evidenca e të njëjtit kanal dhe datë deri në orën e dërgimit. Pyetja e planit në M1, M1 PIKAT, M2 PIKAT, M3 dhe
  Common View nuk marrin këtë automatizim. Kërkohet migrimi `0190` dhe rinisja
  e API-së/botit; lejet e kanalit dhe Message Content kontrollohen veçmas.

- Discord: WFE (`WAITING_CLIENT`) trajtohet si Done vetëm për pyetjet. Host-i
  Mira nuk kërkon progres, vazhdim, afat ose `record_task_discussion` për WFE,
  përfshirë BLL dhe rishikimin PM. Pyetjet personale 1H dhe M2/M3 përjashtojnë
  WFE nga kandidatët; kartat e vjetra M2/M3 mbyllin kontrollet pas rifreskimit.
  Statusi real WFE, Common View, Department Views, Finance, SHTYPI, raportet
  M1/M2/M3 dhe llogaritjet e realizimit nuk kthehen në Done nga ky rregull.

- Simbolet e prioriteteve `!`, `!!`, `!!!`: PX Notes ka legjendë përmbledhëse
  dhe tabelë të detajuar; Common View ka legjendë në ekran dhe HTML të veçantë
  për printim. My View në Development, Graphic Design dhe Product Content
  përdor `task-one-h-marker-legend.tsx`; Finance përdor editorin e përbashkët.
  PX JAV, regjistrimet dhe SHTYPI Tomorrow kanë lista të veçanta simbolesh.
  Kontrollo validimet e Task/GaNote/PlanNote, `task_marker.py`,
  `primeflow_report.py` dhe `tomorrow_print_report.py` për raportet, printimin
  dhe Excel. `DOUBLE_EXCLAM` ruan `!!`; `CLIENT_URGENT` ruan `!!!` me kuptimin
  e ri të qëllimit të javës. Kodet ekzistuese ruhen për përputhshmëri.
  Përzgjedhja lejon deri në dy kode të ndryshme, të ndara me presje në
  `one_h_marker`; vlerat me një kod mbeten të vlefshme. `TaskMarkerSelect`
  përdoret në editorët React; preview 1H Today/Tomorrow ka përzgjedhës të vetin
  në iframe. Filtrat duhet të kontrollojnë secilin kod, përfshirë KA/GENT në
  Common View dhe M3/M2_M3 te M3 PIKAT. Kolonat e Task, GaNote, PlanNote,
  historisë dhe inbox-it kërkojnë migrimin `0189_two_task_markers` (32 shenja).
  Renditja në përzgjedhës, filtra, legjenda përmbledhëse/tabela dhe raportet
  e gjeneruara është `!`, `!!`, `!!!`, `?`, pastaj simbolet e tjera.

- Common View: tabela javore (`THIS WEEK` / `NEXT WEEK`) ka kontrolle −/+ për
  çdo rresht. Rreshtat e minimizuar mbajnë etiketën në ekran dhe përjashtohen
  tërësisht nga printimi javor, edhe nga printimi i shfletuesit. Gjendja ndahet
  mes dy javëve gjatë qëndrimit në faqe. Eksporti Excel dhe raportet e veçanta
  1H SHTYPI Today/Tomorrow nuk përdorin këtë gjendje minimizimi.
  Kartat e detyrave në të dyja javët, pamjet Short, printimin javor dhe
  eksportin Excel javor përdorin rreshtin e parë jo bosh të titullit pa strike.
  Në tabelën javore të Common View, sfondi i pauzës mbulon vetëm kartën e
  detyrës, edhe në pamjet Short dhe printim. Eksporti Excel ngjyros vetëm
  qelizat e ditëve që përmbajnë detyra në pauzë.
  Admin Tasks dhe System Task Instances përdorin të njëjtën API për Excel,
  me kolona ose kategori që nuk prodhojnë rreshtin `PAUZË` të Common View.

- Common View Short filtron detyrat e tabelës javore për This Week dhe Next
  Week para grupimit të kartave. Kontrollo kolonat e hënë–e premte, përfshirjen
  sipas secilit kriter dhe printimin e së njëjtës tabelë. Kreu në ekran dhe
  në printimin javor Short përmbledh kriteret dhe rreshtat ku shfaqen detyrat.
  Te Detyra personale me GA, kontrollo paraqitjen e parë të një ID-je dhe
  kartat e zbehura në ditët vijuese, në ekran dhe në printimin javor Short.
  Për detyrat me `F` ose `GA` kërkohet edhe `08:00`, `DL` ose `!!!`.
  Te PRJK, të dyja pamjet Short
  dhe printimi javor shfaqin detyrat me `08:00`, `DL` ose `!!!`. Te Detyra të tjera
  shfaqen detyrat me `!!!` ose me afat të rëndësishëm. I njëjti
  kriter vlen për P: PX në ekran. Printimi javor Short e fsheh rreshtin P: PX.
  Kontrolli në krye të tabelës krahason detyrat e hapura me datë dhe me shenjë
  me kartat e shfaqura për çdo ditë. Kontrollo ID-të brenda kartave të grupuara,
  detyrat e fshehura nga filtrat, kriteret për P: PX/PRJK dhe ndërrimin e javës.
  Butoni me numrin e detyrave që mungojnë hap dhe mbyll listën. Lista nis e
  mbyllur për secilën javë. Kontrolli përjashtohet nga printimi javor.
  Detyrat pa rresht standard ndahen sipas `project_id`. Detyrat e lidhura me
  projekt shfaqen në rreshtin PRJK të Short, me kartat dhe simbolet e tyre.
  Kartat e Common View dhe të Planifikimit Javor Short, printimi javor dhe
  eksportet përdorin formatin e sasive të Weekly Planner. Kontrollo sasitë
  e regjistruara në detyrë, sasitë për datën dhe përgjegjësin dhe formatin
  javor/ditor për MST/TT në Product Content.
  Te Weekly Planner Short kontrollo edhe me një përdorues të Development
  që sheh karta të Product Content. API-ja e planit sjell sasitë për secilën
  kartë sipas detyrës, përgjegjësit dhe datës, edhe kur tabela e Weekly Planner
  kufizohet në departamentin e përdoruesit.
  Common View Short kërkon edhe `short_products` për kartat e javës, printim
  dhe Excel. Kur API-ja e vjetër nuk sjell sasitë, të dyja pamjet Short
  përdorin sasitë e detyrave të javës sipas ID-së.
  Kontrollo edhe detyrat e planifikuara nga Weekly Planner Short, simbolin e
  kombinuar dhe detyrat me të dyja kriteret. Detyrat me status përkatës shfaqen
  te WFE ose WFC INT. Të dyja pamjet Short dhe printimi e eksporti nga to
  përjashtojnë ditët në pauzë. Kontrolli i detyrave që mungojnë përjashton
  po ashtu ditët në pauzë. WFC INT përfshin
  vetëm detyrat me deadline të shënuar, treguesin 08:00 ose një nga këto simbole.
  Rreshti WFC INT fshihet kur asnjë detyrë e javës nuk plotëson kriteret.
  Rreshti 1H ndahet në AM dhe PM në të dyja pamjet Short dhe në printim.
  Printimi javor Short vazhdon në fletë të tjera kur tabela tejkalon hapësirën
  e një flete. Kontrollo përsëritjen e datave dhe numrin real të fletëve në
  preview dhe në PDF për të dyja javët.
  Titujt e periudhave rreshtohen njësoj në të pesë ditët, edhe te qelizat bosh.
  Kartat 1H nuk përsërisin etiketën AM ose PM të grupit në pamjet Short
  dhe në printimin e tyre. Karta me periudhë AM/PM e shfaq etiketën.
  Pamjet Short dhe printimi i tyre fshehin etiketat COM të kartave.
  Në printimin javor të Common View, kartat e grupuara shfaqin simbolin e kuq
  para inicialeve të përgjegjësve. Simboli i përbashkët shfaqet një herë.
  Kontrollo përgjegjës me simbol të njëjtë, simbol të ndryshëm dhe pa simbol.
  Brenda secilit grup
  zbatohet renditja e departamenteve dhe e përdoruesve nga Weekly Planner.
  Për secilin përdorues rendi është 08:00, deadline i shënuar, pastaj `!!!`.
  Detyrat pa periudhë të caktuar futen te AM me etiketën AM/PM të kartës.
  Common View kërkon `include=tasks,short_tasks` për të marrë edhe detyrat me
  simbol pa rresht standard në `items.important` për PRJK, Detyra të tjera dhe
  rreshtat sipas statusit.
  P: PX fshihet gjithashtu në Excel dhe printimin ditor të Common View, si
  edhe në raportet e gjeneruara 1H SHTYPI Sot/Nesër, përfshirë eksportet
  dhe kopjen SHTYPI të integruar në 1H Reports. Common View i plotë në ekran
  dhe tabela e simboleve për nesër në M3 vazhdojnë ta shfaqin P: PX.

- **Planning → Weekly Planner Short** përdor tekstin dhe rendin e 18 pikave të
  checklistës “PLNF JAV SHORT- E ENJTE”. Ruajtja e vendimeve dhe komenteve
  bazohet te numri i pikës dhe e hëna e javës. Boti i veçantë PX JAV SHORT në Discord
  përdor të njëjtën agjendë dhe e lidh diskutimin me planin e javës pas javës
  lokale të regjistrimit. API-ja e transkriptit dhe lidhja e Discord-it përdorin
  të njëjtin rregull, edhe për regjistrimet ekzistuese. Data e takimit mbetet
  data reale në Mira. Kontrollo që takimi i së enjtes dhe komentet manuale të
  shfaqen te i njëjti plan dhe që lidhja të hapë javën e duhur.
  Faqja hap javën e ardhshme kur adresa nuk përcakton një javë. Lidhjet me
  `?week=` hapin javën e përcaktuar.
  Filtri paraqet të enjtet e muajit dhe datat e javës pasuese për secilën.
  Përzgjedhja e së enjtes hap planin që nis të hënën pas saj.
  Kontrollo pikat 6 dhe 7 veçmas në rreshtin e përbashkët, javët e mëparshme,
  transkriptin e pjesshëm dhe lidhjen me segmentin te Mira → Takimet.
  Kolona është vetëm për lexim. Ruajtja e komenteve dhe vendimeve, burimet e
  gjetjeve, PX Notes, diktimi i detyrave dhe raportet kanë rrjedhat e tyre.
  Çdo përdorues i autentikuar mund ta lexojë kolonën dhe të komentojë.
  Skedat “Pyetjet dhe vendimet” dhe “Plani i javës” përdorin të njëjtën javë.
  Për detyrat e kryera me datë mbylljeje, intervalet shfaqen deri në atë ditë
  përfshirë. Intervalet e ruajtura mbeten në plan. Kontrollo ekranin, Print,
  Excel, PNG, parapamjen dhe intervalet “Nga Short” në Weekly Planner.
  Lidhjet nga Mira dhe Discord hapin pyetjet. “Hap planin” nga PX JAV, lidhjet
  nga Weekly Planner dhe kthimi nga PX Notes hapin skedën e planit.
  Filtri “Departamenti” në krye kufizon tabelën dhe listën e personave
  te “Detyrat aktuale”. Butonat “Print” dhe “Export Excel” përdorin javën
  dhe departamentet e shfaqura në Short, me AM/PM, PV/FEST, detyrat dhe
  shënimet e vendosura. Printimi përfshin ditët e punës me rreshtat SYS,
  FT dhe PRJK, numërimin e faqeve dhe fushat për komente. Takimet externe
  shfaqen në ekran dhe eksportohen në Excel. Excel-i organizon tabelat
  e Short në një skedar me fletë sipas departamentit.
  Detyra ruan theksin në ditën e parë të dukshme për secilin përgjegjës.
  Teksti zbehet në ditët e mëvonshme në ekran, printim, Excel dhe PNG.
  “PNG” hap parapamjen dhe shkarkon tabelën për një departament të zgjedhur,
  me takimet e vendosura në qelizat e tij. Në pamjen “Të gjitha departamentet”,
  butoni “PNG” hap filtrin e departamentit në krye.
  Kontrollo javën Draft dhe të konfirmuar, filtrin e departamentit,
  përjashtimin e takimeve nga printimi dhe kolonat me shumë persona.
  Skeda Plani i javës ruan lidhjet me detyrat
  ekzistuese sipas javës së zgjedhur. Kontrollo shtimin nga dritarja që
  hapet kur klikon titullin e detyrës në Weekly Planner,
  kërkimin në Short dhe zgjedhjen në Create Task nga PX JAV. Butoni
  “Shto në Short” te PX JAV parazgjedh të njëjtën javë të ardhshme si Short,
  lejon zgjedhjen e një jave tjetër dhe shfaq javën ku u ruajt shënimi.
  Kontrollo që “Hap planin” hap pikërisht atë javë. Butoni përditëson KUSH dhe
  ruan lidhjen e shënimit në Short në të njëjtin transaksion. Kontrollo KUSH te
  PX JAV dhe paraplotësimin e përgjegjësve në Create Task. Tabela Short
  përdor detyrat e përzgjedhura dhe vendosjet e ruajtura në Short. Kolonat
  përfshijnë përdoruesit aktivë të punës nga `/users/lookup`, edhe pa detyra.
  Short dhe Weekly Planner respektojnë të njëjtin cilësim `weekly_planner_hidden`.
  Detyra shfaqet një herë për secilin përgjegjës. Kur s'ka vendosje të
  ruajtur, shfaqet të hënën AM dhe mund të konfirmohet aty. Drag-and-drop
  zhvendos kartat në të njëjtën kolonë. Menuja Planifiko cakton ditën dhe
  AM/PM për kartat pa vendosje.
  Gjatë tërheqjes, tabela Short thekson qelizat e destinacionit dhe tregon
  ditën ose intervalin me AM/PM. Tërheqja nga karta ruan AM ose PM të qelizës
  burimore. Kur zgjatet një interval `All day`, parapamja dhe ruajtja
  përfshijnë AM dhe PM deri në ditën e zgjedhur. Për intervalet vetëm AM
  ose PM, zgjatja ruan periudhën fillestare. Kontrollo zhvendosjen,
  zgjatjen, shtimin e intervalit, kalimin jashtë javës dhe anulimin.
  Vendimi i agjendës mund të lidhet me një detyrë ekzistuese. Ruajtja e
  lidhjes e përfshin detyrën në Short pa ndryshuar afatin ose përgjegjësit
  e saj. Kontrollo detyrat e përzgjedhura më parë dhe shënimin PX JAV që
  bashkëjeton me detyrën e krijuar prej tij.
  “Create Task” në PX JAV e përfshin si parazgjedhje detyrën në Short edhe pa
  simbol dhe ruan intervalin Nga/Deri për çdo përgjegjës gjatë krijimit.
  Kontrollo që shënimi i konvertuar të mbetet në PX JAV dhe PX Notes, si dhe
  që intervali të shfaqet në tabelën Short, Print, Excel dhe PNG.
  PX JAV dhe gjetjet e pikës 8 në Short kanë të njëjtin redaktues të
  planifikimit dhe listë me shumë përgjegjës. Përzgjedhësi i përbashkët tregon
  inicialet edhe në listën e hapur. Kontrollo kërkimin me iniciale dhe emër,
  si dhe përzgjedhjen te “Shto në Short” dhe “Cakto detyrën edhe te persona të tjerë”.
  Në PX JAV, This Week është java e ardhshme që hap Short si parazgjedhje.
  Next Week është java pas saj. Zgjedhjet ruajnë datën e së hënës dhe pika 8
  i shfaq në raport me javën e hapur në Short. Shenja e vjetër J.T. pa datë
  shfaqet si This Week për javën që hap Short si parazgjedhje.
  Tabela e Short lexon pushimet nga `/common-entries/blocks`, si Weekly
  Planner. Kontrollo që shenja PV të dalë te personi dhe datat përkatëse,
  në të dyja qelizat për pushimin gjithëditor dhe sipas orarit për AM ose PM.
  Festat PX janë për gjithë stafin. Short dhe pamja e Weekly Planner për
  të gjitha departamentet kërkojnë blloqet e festës për të gjithë stafin.
  Provo një llogari stafi në Development që hap PCM në Short
  dhe kontrollo AM, PM, Print, Excel dhe PNG. Pushimet individuale
  vazhdojnë të kufizohen sipas lejeve të llogarisë.
  Qeliza me pushim te Short ndjek pamjen e Weekly Planner: sfond gri,
  etiketa “PV/FEST” dhe shënimi i pushimit. Kur ndryshon pamja te njëra,
  kontrollo edhe tjetrën, printimin e Weekly Planner dhe Snapshots.
  Në gjysmëditët PV/FEST te Short nuk dalin dhe nuk vendosen detyra: intervali
  i heq ato gjysmëditë, dhe detyra që binte vetëm në PV kalon te gjysmëdita e
  parë e lirë e personit. I njëjti rregull (`avoid_leave`) përdoret në
  konfirmim, që nisja dhe pauzat në Weekly Planner të mos bien në pushim.
  Shënimet që kanë datën e javës së hapur në Short dalin në krye të listës
  anësore “Shënime nga PX JAV”, me etiketën This Week. Ato pa interval të
  ruajtur theksohen me të kuqe dhe numërohen në krye. Pas vendosjes te një
  person dhe një interval, etiketa tregon “Në plan”. Kontrollo renditjen kur
  ndërrohet java, kur ndryshohet shenja te pika 8 dhe pas vendosjes në plan.
  Raporti PX JAV Kontrolli e lexon shenjën sipas datës së raportit dhe e
  shfaq në Excel, Word, PDF dhe në përmbledhjen e emailit. Kontrollo kalimin në javën e re
  dhe shënimet e vjetra me J.T.
  Karta Short lejon ndryshimin e simbolit dhe llojit, si dhe shtimin e
  përgjegjësve në draft. Filtri i departamentit kufizon tabelën Short dhe
  listën e personave te Detyrat aktuale. Konfirmimi krijon detyrat e
  munguara nga PX JAV dhe PX Notes në të njëjtin transaksion, ruan intervalet
  për detyrat reale dhe ruan Start Date dhe progresin kur detyra ka një
  nisje ekzistuese. Nisja nga intervali i parë caktohet për detyrat e reja
  ose pa Start Date. Kontrollo një detyrë të enjten dhe të premten që vazhdon të
  hënën. Ditët e punës pas nisjes pa interval marrin pauzë brenda javës që po
  konfirmohet. Për një detyrë të përbashkët me një
  rresht të vetëm, pauza përdor ditët e lira për të gjithë përgjegjësit.
  Kontrollo rikonfirmimin, pauzat manuale, intervalet AM/PM, Weekly Planner
  dhe pasqyrimin e nisjes e të pauzës në Common View, My View, Development,
  Graphic Design, Product Content, Finance, Task Details, Realization,
  1H SHTYPI Today/Tomorrow dhe raportet 1H e M1/M2/M3.
  Lista anësore e PX JAV përdor gjetjet e pikës 8. Tërheqja ose zgjedhja e
  personit dhe ditës ruan intervalin dhe përditëson KUSH. Provo shtimin e një
  intervali tjetër dhe të një personi tjetër për të njëjtin shënim.
  Shënimi i ri nga qeliza mund të caktojë nisjen dhe një afat më vete me
  AM/PM. Te nisja, kutia “All day” zgjedh AM dhe PM. Zgjedhja e të dyja
  periudhave shënon “All day” dhe rezervon të dyja qelizat e ditës së nisjes.
  Afati i caktuar ruhet gjatë zhvendosjes dhe kalon te detyra pas
  konfirmimit. Kontrollo këto data te PX Notes, Create Task, “Ndrysho planin”
  në Weekly Planner dhe në pamjet që lexojnë detyrat e ruajtura.
  Çdo përdorues i autentikuar mund ta konfirmojë javën pasi të jenë vendosur
  detyrat. Menaxheri ose administratori mund ta rihapë për ndryshime.
  Konfirmimi ruan emrin dhe datën.
  Kontrollo refuzimin e shkrimeve kur java është e konfirmuar nga
  Weekly Planner, PX JAV dhe Create Task me përfshirjen në Short. Komentet,
  transkripti dhe përditësimet e detyrave burimore vazhdojnë të shfaqen.
  Detyrat aktive me kodin `CLIENT_URGENT` (`!!!`) shfaqen automatikisht
  nga java kur hyn në fuqi simboli dhe në javët pasuese derisa detyra të
  mbyllet ose simboli të hiqet. Për shenjat pa datë efektive përdoret data e
  krijimit. Nga java që nis më 28 dhjetor 2026, detyrat me datë nisjeje pas së
  premtes së javës së zgjedhur përjashtohen nga tabela, “Detyrat aktuale”,
  kërkimi dhe agjenda e Short. Për javën 28 dhjetor 2026–1 janar 2027,
  rregulli i ri i intervaleve zbatohet vetëm në kolonat e përgjegjësve të
  Product Content (PCM). Në javën e 4 janarit 2027 zbatohet në të gjitha
  departamentet përveç Development. Nga java e 11 janarit zbatohet edhe
  në Development. Aty ku zbatohet rregulli i ri, tabela
  Plan shfaq edhe detyrat aktive josistemore me data
  që prekin javën. Për çdo ditë nga nisja deri në afat
  përdoret AM, PM ose All day i detyrës. Me vetëm një datë përdoret ajo ditë.
  PV/FEST përjashton gjysmëditën e zënë nga intervali burimor. Vendosjet e
  ruajtura në Short kanë përparësi. Kartat që hyjnë vetëm nga datat
  shfaqen në Plan, Print, Excel dhe PNG. Kalojnë në planin që ruhet dhe
  lexohet nga Weekly Planner pasi të vendosen në Short. Kontrollo ndarjen
  në dy javë, zhvendosjen dhe konfirmimin pa shtuar pauza te detyrat që
  shfaqen vetëm nga datat. Për javën 21–25 dhjetor dhe javët më të hershme
  përdoret sjellja ekzistuese.
  Due date nuk kufizon përfshirjen automatike nga simboli urgjent.
  Kontrollo simbolin e vetëm dhe atë të kombinuar, javët pas afatit, mbylljen,
  heqjen e simbolit, kopjet kur detyra është zgjedhur dhe ruajtjen e vendosjes.
  Shënimet e hapura PX JAV me `!!!` dhe person të caktuar te `KUSH` përfshihen
  automatikisht te ai person nga java e simbolit. Short përdor ID-të e ruajtura
  dhe njeh emrin e plotë ose username-in unik në shënimet e vjetra. Kontrollo
  ricaktimin e personit, zhvendosjen në Short, përdoruesit e fshehur, heqjen e
  simbolit dhe mbylljen. Shënimet e shtuara manualisht ruajnë vendosjet e tyre.
  Pas konvertimit përfshirjen automatike e merr detyra e lidhur.
  Short përfshin edhe detyrat aktive josistemore me treguesin `08:00` në titull
  ose me `is_deadline_important` nga java e afatit dhe në javët pasuese derisa
  të mbyllen ose të hiqen të dyja shenjat. Kur mungon afati, përdoret fillimi
  ose data e krijimit. Afatet e fundjavës hyjnë të hënën pasuese. Datat
  llogariten sipas zonës së aplikacionit. Aty ku zbatohet rregulli i ri,
  kartat me data përdorin intervalin e detyrës. Kur një kartë prioritare bartet jashtë
  intervalit ose nuk ka data, përdoret e hëna me periudhën e detyrës. Kur
  e hëna është PV/FEST, kontrollo që detyra AM/PM të kalojë në një qelizë
  të lirë të së njëjtës periudhë dhe All day të marrë të dyja kur janë të lira.
  Kontrollo detyrën me të dyja shenjat, kopjet sipas përgjegjësit, kufijtë e javës,
  dhe zhvendosjen, shtimin ose heqjen e intervalit fillestar.
  X në kalendar heq vetëm vendosjen në qelizën e zgjedhur, edhe kur detyra
  është futur automatikisht nga `CLIENT_URGENT`. Heqja e qelizës së fundit
  e heq kartën nga Short. Detyra mbetet në “Detyrat aktuale” dhe shënimi
  mbetet në PX Notes. Kontrollo vendosjen e parazgjedhur, qelizat e tjera
  të së njëjtës detyrë dhe rifreskimin.
  Kur e njëjta detyrë tërhiqet përsëri nga paneli “Detyrat aktuale” ose nga
  “Shto interval” në kartë, ruhet edhe vendosja e mëparshme. Doreza blu
  shtrin vetëm intervalin e kartës deri në qelizën ku lëshohet. Kontrollo dy
  intervale me një hapësirë bosh ndërmjet, lëvizjen dhe zgjatjen e secilit
  veçmas, lëshimin e përsëritur në të njëjtën qelizë dhe rifreskimin.
  Kur PV/FEST mbulon gjithë intervalin, Short e shfaq kartën në gjysmëditën
  e lirë. Provo zgjatjen nga ajo qelizë dhe kontrollo që një qelizë burimi e
  vjetruar të japë ende gabimin e konfliktit.
  Pas konfirmimit, Weekly Planner merr intervalet e ruajtura në `placement`
  përmes `include_short=true`. Detyrat reale shfaqen te përgjegjësi, data dhe
  AM/PM i ruajtur. Kur një kartë në të njëjtën qelizë ka të njëjtën ID detyre,
  merr etiketën “Nga Short”. Kur nisja dhe afati bien në të njëjtën datë lokale,
  Weekly Planner shfaq intervalet nga Short vetëm në atë datë, edhe në parapamje.
  Me versionet më të vjetra të API-së, pamja e zakonshme kontrollon edhe datat
  e detyrave që merr te lista e planifikimit, sipas ID-së së detyrës.
  Kartat nga Short përdorin ngjyrat e statusit të Weekly Planner. “Ndrysho planin”
  hap të njëjtin redaktues edhe për detyrat e projektit, të shpejta dhe sistemore.
  “Hiqe vetëm nga kjo qelizë” përdor përjashtimin ekzistues sipas detyrës,
  personit, datës dhe AM/PM. Përjashtimi vlen edhe për kartat nga Short në
  Weekly Planner dhe në parapamjen e tij. Stafi mund të heqë intervalet e
  konfirmuara nga Short në departamentin e vet. Kontrollo që karta AM të hiqet pas
  rifreskimit, ndërsa karta PM, plani burimor në Short dhe periudha në Daily
  Report të ruhen.
  Në parapamjen nga Short, redaktimi i planit nuk shfaqet.
  Kontrollo një qelizë bosh, disa intervale, qelizat e hequra,
  një interval që përkon me kartën ekzistuese, PV/FEST, rihapjen e javës dhe
  konfirmimin pas ndryshimit. Vendosjet automatike të paruajtura dhe kartat
  e shënimeve në Short nuk hyjnë në Weekly Planner. Printimi dhe Excel-i i
  Weekly Planner, PX JAV dhe raportet përdorin planifikimin burimor të detyrës.
  “Parapamje në Weekly Planner” hap javën e zgjedhur të Short vetëm për lexim.
  `preview_short=true` shfaq të njëjtat intervale të ruajtura ndërsa java është
  Draft. Kontrollo kthimin te e njëjta javë dhe që parapamja nuk konfirmon javën
  ose nuk i shfaq intervalet Draft në pamjen e zakonshme.
  Klikimi në qelizën e stafit krijon një PX Note me datën dhe periudhën
  e qelizës. Karta me ngjyrë të kaltër dhe lidhja me shënimin ruhen në Short.
  Në ekran dhe në printim, PX Notes shfaq chip-in “Nga plani javor Short” poshtë tekstit dhe
  inicialet e përgjegjësit në “PËR”. Rreshtat e redaktueshëm “Start” dhe
  “Due” ruhen në tekst, ndaj shfaqen edhe në Excel dhe raportet që përdorin
  tekstin e PX Notes. Zhvendosja në Short përditëson rreshtat e gjeneruar
  që nuk janë redaktuar. Pas konvertimit, “PËR” përdor përgjegjësit e detyrës.
  Migrimi 0237 plotëson rreshtat që mungojnë në shënimet ekzistuese nga Short.
  “Krijo detyrë” hap formularin e PX Notes me personin,
  fillimin, afatin dhe periudhën e përfundimit të paraplotësuar. Kontrollo
  lëvizjen, disa intervale, rifreskimin, përsëritjen e ruajtjes dhe kthimin
  nga formulari në të njëjtën javë. Detyra e krijuar përdor rrjedhën standarde
  të PX Notes në Weekly Planner, Common View, My View, pamjet e departamenteve,
  Finance, 1H SHTYPI Today/Tomorrow dhe M1/M2/M3.
  Paneli “Detyrat aktuale” lexon detyrat aktive të personit të zgjedhur.
  Klikimi te emri e zgjedh personin në filtër.
  Titulli në panel paraqet të plotë rreshtin e parë të detyrës dhe mbështillet
  në gjerësinë e panelit.
  Paneli ngarkon automatikisht të gjitha faqet e detyrave dhe zgjatet me
  përmbajtjen, me lëvizje në nivel faqeje.
  Zgjedhja e personit vendos tabelën e departamentit të tij pranë panelit.
  Kontrollo një departament poshtë në listë, lëvizjen në një listë të gjatë
  dhe kthimin te “Të gjitha departamentet”.
  Në laptop, kontrollo gjerësinë e kolonave të personave, mbështjelljen e
  titujve të detyrave dhe takimeve dhe kreun ngjitës të agjendës gjatë lëvizjes.
  Paneli dhe kërkimi “Shto detyrë ekzistuese” përjashtojnë detyrat e sistemit.
  Kontrollo kalimin mes personave, listat me mbi një faqe, vendosjen nga paneli te dita dhe
  AM/PM e zgjedhur dhe ruajtjen vetëm për përgjegjësin e zgjedhur në Short.
  Renditja e departamenteve është Development, Graphic Design, PCM, GA, Finance,
  pastaj departamentet e tjera. Short nuk ka seksion “Pa departament”.
  Kontrollo që zhvendosja të ruhet pas rifreskimit dhe që përgjegjësit e
  tjerë të së njëjtës detyrë të ruajnë vendosjet e tyre. Kopjet me origjinë të përbashkët
  shfaqen sipas vendosjes së secilit përgjegjës. Detyrat ose përgjegjësit
  që mungojnë në tabelën e javës mbeten te “Pa vendosje në tabelë”.
  Butoni × te një kartë heq vetëm qelizën AM/PM të atij përgjegjësi.
  Kontrollo një qelizë në mes dhe në fund të intervalit, si dhe ruajtjen pas
  rifreskimit. My View, pamjet e departamenteve, Finance, Common View, 1H dhe
  M1/M2/M3 vazhdojnë të lexojnë detyrat origjinale.
  Plani i konfirmuar lexon takimet externe dhe statuset nga `/meetings` dhe
  `/meetings/occurrence-statuses` për javën e zgjedhur. Kontrollo që takimi shfaqet
  te secili pjesëmarrës sipas datës dhe AM/PM, që takimet pa përgjegjës shfaqen
  një herë në panelin e përbashkët dhe që rastet e anuluara fshihen nga plani.
  Kontrollo edhe takimet periodike dhe që pikat 6/7 tregojnë javën pasuese.
  Pika 1 lexon PV/festat nga kalendari Microsoft dhe përdor PV/FEST
  të PrimeFlow kur Microsoft nuk përgjigjet. Sinkronizimi i kalendarit të
  përbashkët ruan kategorinë `PX HOLIDAY` si Festë PX, një hyrje gjithëditore
  për ekipin në çdo datë të ngjarjes. `DE HOLIDAY` ruhet si Festë Externe
  informuese. Ndryshimi i datës, kategorisë ose anulimi në Microsoft
  pasqyrohet në hyrjet e sinkronizuara brenda intervalit të kontrolluar.
  Common View lexon PV nga Outlook për javën aktuale dhe javët e ardhshme që
  hap përdoruesi. Për ditët përtej sinkronizimit automatik lexon edhe Festë
  PX, Festë Externe dhe TAK EXT. Takimet e lexuara para importit shfaqen për
  informim. Kontrollo një javë të largët, ndryshimet pas rifreskimit dhe
  përdorimin e hyrjeve të ruajtura kur Outlook nuk përgjigjet. Detyrat dhe
  takimet e krijuara në PrimeFlow lexohen sipas datave të planifikuara.
  Festë PX nga Common View mund të krijohet edhe manualisht për një ditë
  ose për interval me `Until (optional)`. Data e fundit përfshihet dhe
  API-ja i ruan të gjitha datat bashkë. Kontrollo
  disponueshmërinë në Meeting Scheduler, AM/PM dhe konfirmimin te Short,
  Weekly Planner dhe Snapshots, 1H SHTYPI Sot/Nesër, 1H Reports, M1/M2/M3,
  PIKAT dhe kontrollet që përdorin praninë. Festat externe vazhdojnë të
  shfaqen në Common View, pikën 1 të Short dhe tabelën e festave në M1.
  Pika 2 lexon PRJK nga Common View
  për të hënën deri të premten, bashkon projektet e përsëritura sipas ID-së
  dhe shfaq gjithë listën menjëherë.
  Klikimi te projekti në pikën 2 hap listën e plotë të detyrave aktive
  të hapura për atë projekt, me lidhje te detyra dhe projekti.
  PRJK në Common View dhe pika 2 shfaqin projektin për ditët me të paktën një
  detyrë të hapur. API-ja shënon emrat e detyrave të hapura me `openAssignees`
  dhe përdor `null` për ditët pa detyrë të hapur. Mbulimi 1H dhe Admin Tasks
  përdorin të dhënat e plota të PRJK.
  Pikat 4 dhe 9 janë kontrolle manuale. Pika 12 lexon Weekly Planner dhe Projects.
  Pikat 6 dhe 7 paraqiten
  bashkë me listën e plotë të takimeve externe të javës pasuese, me datën
  dhe orën e fillimit në zonën kohore të PrimeFlow për secilin takim. Klikimi
  te titulli hap detajet në Short. Lidhja te shënimet hap datën e seancës së
  zgjedhur, edhe për takimet periodike. Vendimet
  dhe komentet ruhen sipas numrit të secilës pikë. Butoni “Anulo” përdor API-në
  e statusit për datën e takimit, me të njëjtat efekte te detyrat e gjeneruara,
  takimet e lidhura dhe raportet si anulimi nga Common View dhe M1. Takimet e
  anuluara mbeten në listë me statusin “Anuluar”. Pika 8 shfaq shënimet e
  hapura të PX JAV pa task të lidhur (të kaltrat), me komentin, PLAN dhe DL
  nga burimi kur janë plotësuar. Shënimet pa “Planned for” dhe shënimet e
  diskutuara mbeten të dukshme. Përjashtohen shënimet me “Planned for” pas
  së dielës së javës së dytë që pason javën e zgjedhur. Kontrolli i taskave
  përdor të njëjtën përmbledhje sipas origjinës si PX JAV.
  Pika 8 shfaq rreshtin e parë të secilit shënim si titull, i cili
  mbështillet sipas gjerësisë së kolonës.
  Shigjeta hap pjesën tjetër të tekstit dhe detajet direkt poshtë titullit.
  Te pika 8, titulli dhe vazhdimi i shënimit të hapur theksohen bashkë në
  një kartë të vetme. Lidhja çon te shënimi në PX JAV.
  Shenjat e ruajtura `[[added]]` dhe `[[done]]` nuk shfaqen si tekst.
  Butonat DISK dhe Close shfaqen pranë titullit te pika 8 dhe ruajnë
  statusin me PATCH të PX JAV.
  Shënimi i mbyllur hiqet nga pika 8; shënimi i diskutuar mbetet i
  dukshëm sa kohë është i hapur. PX JAV Kontrolli dhe eksportet lexojnë
  statuset e ruajtura nga i njëjti burim.
  Kolona KOMENT te PX JAV ofron zgjedhje standarde dhe koment manual.
  “31.12”, “PAS J.T” dhe zgjedhja e një date fshehin shënimin nga pika 8
  deri në datën e rikontrollit në zonën kohore të PrimeFlow. “NUK ËSHTË J.T”
  ka të njëjtën sjellje si “PAS J.T” dhe rishfaqet të hënën e javës pas
  javës tjetër. Për komentet pa datë të shprehur, java llogaritet nga
  data e përditësimit të shënimit. Pritja nga
  klienti ose konfirmimi i brendshëm pa datë e fsheh deri në ndryshimin
  e komentit. “INFO” dhe “J.T” nuk shtojnë kufizim në Short. Komenti ruhet
  me PATCH ekzistues dhe lexohet edhe nga PX JAV Kontrolli dhe eksportet.
  Create Task propozon Due date nga DL i vlefshëm, përgjegjësit e identifikuar
  nga KUSH dhe llojin e detyrës kur lejohet nga projekti. Detajet e tjera
  të planifikimit lexohen te detyra e lidhur. Një koment me datë rikontrolli
  plotëson DL bosh ose e shtyn DL që bie më herët. Komenti dhe DL ruhen
  me të njëjtën kërkesë, ndërsa DL që bie më vonë ruhet.
  Butoni “Rifresko gjetjet” i rilexon burimet. Kur ndryshojnë fushat
  ose rregullat e këtyre burimeve, kontrollo edhe gjetjet te Weekly Planner
  Short. Komentet dhe vendimet ruhen përmes API-së së vet.
  Te pika 16, “Shto takim intern” përdor të njëjtën llogaritje të
  përsëritjes dhe API kontrolli të orarit si Common View. Takimi ruhet
  përmes API-së ekzistuese dhe lexohet nga pamjet dhe raportet e TAK INT.
  Pika 18 lexon rreshtat personalë KA dhe GENT nga Common View për të hënën
  deri të premten e javës së zgjedhur, me klasifikimin e përbashkët të
  prefikseve. Përfshin WFC INT të drejtuara atje dhe përjashton Waiting
  Client. Çdo ID detyre shfaqet një herë edhe kur del në disa ditë.
  Te tabela PX JAV në ekran, SHENIMI ka 400 px dhe PLANIFIKIM 220 px.
  Teksti i shënimit shfrytëzon gjerësinë poshtë ikonave. Printimi i PX JAV
  dhe eksportet Excel, Word dhe PDF kanë dimensionet e tyre.

- Eksporti `/exports/checklists.xlsx` përdoret nga checklistat e Product Content
  dhe kontrollon edhe shabllonet globale sipas `group_key`: MST, TT dhe
  shabllonet e takimeve eksportohen nga ADMIN dhe MANAGER; STAFF mbetet i
  kufizuar. Checklistat e projektit/detyrës ruajnë kontrollin e departamentit.
  Ndryshimi i lejes së eksportit nuk ndryshon lejet e redaktimit të shablloneve
  dhe nuk shton butona eksporti në faqe që nuk e përdorin këtë endpoint.
  Te Product Checklist i MST, përshkrimi i rreshtit `RREGULLA` me fjalën kyçe
  `OTTO PRODUKT CODE` shfaqet edhe sipër tabelës dhe në eksportin Excel.
  Kontrollo të dyja paraqitjet kur redaktohet ky rresht.
  Në shabllonet dhe checklistat e projekteve MST dhe TT, `No` është
  pozicioni në të gjithë tabelën Product. Kontrollo shtimin dhe zhvendosjen
  midis rreshtave me `PATH` të ndryshëm dhe renditjen në eksportin Excel.

- Butoni i zgjerimit të titullit (`CollapsibleTaskTitle`) rreshtohet në skajin
  e kolonës për My View te Development, Graphic Design dhe Product Content
  (WFC INT, Project Tasks, Fast Tasks, System Tasks), si dhe te
  tabela Finance. `alignToggle` kërkon mbështjellës `relative` me hapësirë `pr-8`;
  në pamjen Department të tri departamenteve rreshtimi i zakonshëm ruhet.
  Ky komponent nuk përdoret nga raportet ose eksportet.
  Tabelat My View përdorin `table-fixed` dhe `MyViewTaskColumns` për gjerësi
  të pavarura nga titulli i zgjeruar; Finance ka kolonat e veta fikse.
  Zgjerimi ndryshon lartësinë e rreshtit, pa rillogaritur gjerësitë e kolonave;
  butoni ruan pozicionin vertikal në ekran gjatë hapjes/mbylljes.

- Filtrat “Vetëm me strikes > 0” dhe “Vetëm Done” përdoren te 1H Reports
  (admin dhe staff, përfshirë BLL dhe SHTYPI brenda raportit) dhe SHTYPI Today.
  Aktivizimi i njërit çaktivizon tjetrin; filtrohen së bashku karta dhe datat,
  dhe fshihen grupet/rreshtat bosh. Statusi ruhet në HTML si `data-task-status`;
  raportet e vjetra të ngrira pa këtë fushë dallojnë Done nga ngjyra e kartës.
  SHTYPI Tomorrow nuk ka këta filtra. Filtrat veprojnë në preview; shkarkimet
  dhe email-et e gjeneruara në server ndjekin raportin e plotë, si për Strikes.

- Totali i strikes te 1H Reports llogaritet nga fillimi deri në fund të
  slotit. Filtri shfaq detyrat me strike të reja në të njëjtin interval.
  Kur është aktiv, etiketa “Strikes blu” tregon intervalin e slotit
  në 1H Reports dhe intervalin e fundit të përfunduar në SHTYPI Today. Totali
  dhe filtri zbatohen edhe në SHTYPI të integruar në raportin e GA. Ngjyra e
  pikave në 1H Reports (përfshirë BLL) ndjek intervalin e slotit: kaltër për
  pikën e kryer në interval, gjelbër për pikën e kryer më herët po atë ditë,
  gri për ditët e mëparshme ose pa datë. Raportet e arkivuara me seksionin
  “STRIKES TË DITËS” ruajnë intervalin e tyre origjinal.
  Kontrollo preview, filtrin Strikes, email, Word/PNG/Text dhe raportet
  historike. SHTYPI Today më vete dhe Mira Host përdorin dritaret e slotit.
  Në preview, email dhe Word, përputhja për vijën e strike pastron hapësirat
  dhe orën/datën e pikës me të njëjtin rregull si teksti i shfaqur.

- Përjashtimi i personave me mungesë gjithë ditën/PV në raporte ndahet te
  `backend/app/services/report_attendance.py`. Rregulli ndjek 1H Reports:
  mungesa/PV që mbulon 08:00–16:00 përjashton personin nga puna e raportuar;
  mungesa e pjesshme nuk e përjashton. Detyrat e përbashkëta ruhen vetëm për
  përgjegjësit e pranishëm, pa ndryshuar caktimet në databazë.
  Kontrollo M1/M2/M3, të tri PIKAT, tabelat hyrëse të SHTYPI Tomorrow,
  përmbledhjen F/GA/P/M2, inicialet e komenteve/takimeve, GA/HV, Daily Report,
  RLZ, End Week BZ, PX JAV Kontrolli, Weekly Planning Check dhe Discord.
  M3 përdor datën e raportit për punën e sotme dhe datën pasuese të punës për
  seksionet `N-`; tabelat hyrëse të SHTYPI Tomorrow përdorin ditën që mbyllet.
  Eksportet me interval përdorin ditët e punës të intervalit, jo mungesën e
  sotme për një raport të një periudhe tjetër; personi përjashtohet nga
  përmbledhja e periudhës kur është i padisponueshëm në të gjitha ato ditë.
  Pikat dhe tabelat e ruajtura filtrohen edhe gjatë leximit/preview/email/eksportit.
  Tabela PV në M1 tregon pushimet e ditës së raportit dhe tabela PV në M3
  pushimet e ditës pasuese të punës. Këto dy tabela ruajnë edhe personat me
  pushim tërëditor. Pika e parë Auto-filled në M1 rendit Vonesa, Mungesa dhe
  PV, pastaj shënimin manual për planin. Draftet e vjetra zhvendosin vetëm
  tabelën PV nga pika e festave dhe takimeve. Për raportet e sotme të ruajtura para korrigjimit, tabela
  PV rindërtohet nga Common View gjatë hapjes dhe preview-t. Kontrollo edhe
  emailin dhe bashkëngjitjet Word/PNG të gjeneruara nga M1 dhe M3.
  Snapshot-et aktuale të SHTYPI kanë `attendance_filter_version=2`; kopjet e
  vjetra aktualizohen para mbylljes. Arkivat e ngrira në 16:00 (të premten 15:50) dhe skedarët e
  dërguar më parë mbeten dokumente historike dhe nuk rishkruhen me të dhëna të reja.
  Formulari Common View ka “All day” edhe për Mungese: ruan intervalin ekzistues
  `From: 08:00 - To: 23:00`, që lexohet nga pamja, printimi, eksportet dhe
  kontrollet e konflikteve pa fushë të re në API. Çaktivizimi rikthen orët e
  zgjedhura për mungesë të pjesshme; zgjedhja është e ndarë nga “All day” i PV.

- Mira regjistruese hyn në kanalin 1H edhe në 07:59, 08:10 dhe 13:15 në ditët e punës, sipas
  `DISCORD_1H_AUTO_JOIN_TIMES` dhe `APP_TIMEZONE`. Kontrollo hyrjen në Discord,
  gjendjen te `mira-kontrolli` dhe ruajtjen te Mira → Shënimet dhe PX Notes.
  Në 08:10 kontrollo që takimi aktiv të vazhdojë pa rihyrje. Kur Mira hyn në
  08:10, pret 5 minuta nëse nuk hyn askush. Raporti i kontrollit GA për M1
  përdor vetëm regjistrimin e 07:59. Mira Host dhe Mira Zhvillim kanë orare të veçanta.
  `DISCORD_1H_AUTO_OWNER_DISCORD_ID` cakton organizatorin e regjistrimit
  automatik 1H dhe përdoruesin me të cilin Mira Host krijon PX Notes dhe detyra
  nga ato shënime. Kur ndryshon organizatori, kontrollo lidhjen aktive me Discord,
  departamentin dhe ruajtjen e shënimeve, si dhe autorësinë e detyrave të reja 1H.

- Hyrja automatike e Mira Zhvillim dërgon `request_id=autoai-YYYYMMDDHHMM`
  (tentativat pasuese shtojnë `-2` / `-3`). Skema `VoiceStart` te
  `backend/app/schemas/discord_voice_meeting.py` duhet t'i pranojë bashkë me
  `auto1h-` dhe ID-të numerike të nisjeve manuale; përndryshe API-ja e refuzon
  nisjen para krijimit të sesionit. Kontrollo endpoint-in `/voice-meetings/start`
  në të dy API-të aktive, panelin mira-kontrolli dhe ruajtjen te Mira/PX Notes.
  Testet me skema të izoluara të shënimeve duhet të krijojnë edhe `MeetingNote`,
  sepse leximi i `GaNote` ngarkon flamurin `from_meeting` përmes `meeting_notes`.

- Konfirmimi i klikimeve në Discord përdoret nga panelet 1H dhe Mira Zhvillim në
  `mira-kontrolli` dhe nga butonat e regjistrimit e të shënimeve në mesazhe.
  Kontrollo konfirmimin para thirrjeve në PrimeFlow, dukshmërinë në kanalin
  e kontrollit dhe në kanalet personale, si dhe ruajtjen te Mira / PX Notes.
  Kur Discord kthen `10062`, logu i botit tregon moshën e klikimit në hyrje
  dhe kohën e kërkesës së konfirmimit. Veprimi i skaduar nuk ekzekutohet.
- Deploy-et me ndryshime të verifikuara vetëm në API i mbajnë 1H dhe Mira Zhvillim
  aktivë. Të dy botët përdorin gateway-n lokal `18080` që ndjek API-në aktive.
  Kontrollo panelin `mira-kontrolli`, komandat personale, raportet Discord dhe
  njoftimin e përfundimit të `/push` me botin që vazhdon të punojë. Kur duhet
  rinisje, kontrolli i takimeve aktive vazhdon të zbatohet për të dy regjistruesit.
- Release-i i Mirës përgatit kodin, konfigurimin dhe varësitë në një dosje të
  izoluar. Pas ndërrimit verifikon lidhjen, leximin dhe përditësimin e panelit,
  butonin “Fillo” dhe lejet në kanalin zanor për secilin regjistrues. Nëse
  verifikimi dështon, deploy-i rikthen release-in e mëparshëm. Testo klikimin
  dhe hyrjen reale në Discord në një provë të veçantë. Kontrolli i deploy-it
  nuk nis një regjistrim. Ruaj radhën e rikuperimit të transkripteve të Mira Host
  në të njëjtën dosje, pavarësisht versionit të botit.
  Nisjet automatike të 1H dhe Mira Zhvillim nuk harxhojnë tentativa gjatë
  verifikimit. Ato rifillojnë brenda dritares ekzistuese prej katër minutash.

- Taskat e krijuara drejtpërdrejt nga Regjistrimet krijojnë PX Note me
  `knowledge_type=RECORDING` dhe lidhjen `ga_note_origin_id`. PX Notes shfaq
  etiketën `REC` pranë etiketave të tjera; printimi klonon të njëjtën tabelë
  dhe e përfshin etiketën. Kjo vlerë nuk është kategori Knowledge PX.
  Shënimet e dërguara nga Takimet identifikohen nga lidhja ekzistuese
  `MeetingNote.ga_note_id` dhe API-ja kthen `from_meeting=true` për
  etiketën `TAK`, edhe për shënimet e vjetra dhe të bashkuara. `RECORDING`
  ka përparësi kur ekziston; etiketat nuk ndryshojnë të dhënat e ruajtura.

- Development, Graphic Design dhe Product Content përdorin
  `CollapsibleTaskTitle` për titujt në listat All (WFC INT,
  Project Tasks, Fast Tasks dhe System Tasks), me rreshtin e parë dhe `+`/`-`
  vetëm në My View. Department View ruan tekstin e plotë. Finance përdor të
  njëjtin komponent në tabelën e vet. Daily Report, printimet e departamenteve
  dhe eksporti Excel i Finance kanë renderues të veçantë dhe ruajnë sjelljen
  ekzistuese.

- Regjistrimi i ekranit përdor `RecordingCapture` për nisjen te Regjistrimet
  dhe për “Ndaj ekranin përsëri” si në panel ashtu edhe në shiritin global të
  regjistrimit. Të dyja kërkesat `getDisplayMedia` përdorin
  `audioSelection: "preferred"` dhe `systemAudio: "include"` që shfletuesit që
  i mbështesin të parapëlqejnë ndarjen me audio. Këto janë preferenca: përdoruesi
  dhe shfletuesi vendosin përfundimisht çfarë ndahet. Kontrollo të dyja rrugët;
  kjo nuk ndryshon Mira/Discord, takimet, PX Notes, raportet apo regjistrimet
  e ruajtura më parë.
  Kur burimi aktiv i audios së sistemit humbet dhe ekrani vazhdon të ndahet,
  shiriti global paralajmëron dhe lejon ndarjen e ekranit përsëri pa e mbyllur
  regjistrimin. Provo edhe butonin në panel, anulimin e dialogut, zgjedhjen pa
  audio dhe fikjen e qëllimshme me “Audio sistemi On/Off”.
  Te detajet e regjistrimit, videoja hapet me “Shfaq videon”; fshehja e ndalon
  luajtjen. Klikimi i kohës së citimit e hap videon automatikisht dhe e çon te
  momenti përkatës. Kontrollo edhe screenshot-in te takimi dhe shkarkimin që
  mbetet i arritshëm kur videoja është e fshehur.
  “Ruaj në…” te detajet hap zgjedhjen e skedarit lokal dhe përdor të njëjtin
  shkarkim të autorizuar `/api/meeting-recordings/{id}/download`, duke dërguar
  videon drejtpërdrejt në disk. Anulimi i dialogut nuk nis shkarkim. Në shfletues
  pa `showSaveFilePicker`, mbetet butoni “Shkarko regjistrimin”. Kjo ruajtje nuk
  përdor File Access dhe nuk zhvendos ose fshin regjistrimin në server.

- “Vetëm audio” te Regjistrimet kap mikrofonin dhe ruhet në të njëjtin historik
  si regjistrimi i ekranit. Kontrollo parazgjedhjen dhe nisjen në iPhone/Android,
  lejet, ndërprerjet, ngarkimin me pjesë, dëgjimin dhe shkarkimin. Detajet e
  takimit, Historia e klientit dhe burimi i shënimeve të takimeve shfaqin llojin
  sipas MIME-it të regjistrimit. Citimet dhe lidhjet me sekonda hapin luajtësin
  përkatës. Screenshot-i kërkon video. Ruajtja private, arkiva FILES, analiza e
  regjistrimit dhe eksporti i kohëve të citimeve përdorin të njëjtën prapashtesë
  të skedarit; kontrollo WebM dhe M4A për audio dhe formatet ekzistuese për video.
  Në iPhone, “Ekran” është veprim më vete poshtë nisjes së audios dhe përdor
  të njëjtën rrugë të kapjes së ekranit kur shfletuesi e mbështet. Kontrollo
  formularin edhe nga lidhjet e Takimeve, çshënimin e konfirmimit dhe statusin
  ON/OFF pas ndryshimit të mikrofonit në panel.

- Radha IndexedDB dhe shiriti i regjistruesit në krye të aplikacionit përdoren
  nga Ekran dhe Vetëm audio. Kapja nis pas krijimit të sesionit lokal. Kontrollo
  nisjen pa rrjet, riprovimin e regjistrimit në API me të njëjtin ID pa kopje,
  datën origjinale dhe lidhjet pas ruajtjes te Takimet e Historia e klientit.
  Këto dy faqe shfaqin edhe statusin lokal për regjistrimet e lidhura dhe
  rifreskojnë të dhënat kur regjistrimi ruhet.
  Ngarkimi i vonuar mbetet në sfond dhe riprovohet
  pas rilidhjes, edhe pas “Ndalo”, sa kohë skeda që nisi regjistrimin është hapur.
  Kontrollo që “Pauzë” / “Vazhdo” të veprojnë vetëm me kërkesë të përdoruesit
  dhe që historiku e detajet të dallojnë skedarin e plotë nga pjesa e ruajtur
  pas ndërprerjes së shfletuesit ose arritjes së kufirit të ruajtjes lokale.
  Gjatë kapjes, regjistruesi kërkon mbajtjen e ekranit ndezur në shfletuesit që
  e mbështesin. Pronari i një regjistrimi të dështuar me fragmente në server
  mund ta rikuperojë si pjesë nga historiku ose detajet. Nëse ka fragmente
  lokale, paneli i rikuperimit ka përparësi. Kontrollo finalizimin, luajtjen,
  arkivën FILES dhe analizën. Auditimi dallon dështimin e nisjes nga braktisja.

- Krijimi i detyrave të sistemit përjashton `User.is_active = false` në
  `system_task_instances.py`, rrugën e vjetër `system_task_occurrences.py` dhe
  detyrat sistemore të takimeve në `meeting_system_tasks.py`. Kontrollo scheduler-in,
  gjenerimin nga API-ja dhe rastin aktiv/joaktiv/riaktivizim; slotet konsumojnë
  ekzekutimet e kapërcyera që të mos gjenerohen prapa pas riaktivizimit.
  `inactive_system_tasks.py` fshin instancat ekzistuese të përdoruesve joaktivë
  në çdo status, gjatë çaktivizimit nga PATCH/DELETE Users dhe scheduler-it.
  Detyrat e përbashkëta ruhen për përgjegjësit aktivë; hiqen lidhjet joaktive.
  Skripti `cleanup_inactive_system_tasks.py` ofron preview dhe `--apply` me
  backup të rreshtave të prekur dhe kontroll pas fshirjes. Instancat e vjetra
  pastrohen vetëm kur tabela `system_task_occurrences` ekziston. Fshirja prek
  edhe historikun e detyrave dhe raportet që lexojnë drejtpërdrejt databazën;
  raportet/snapshot-et e arkivuara nuk rishkruhen. TAK INT 1H janë
  detyra të zakonshme 1H dhe përdorin rrugë tjetër. ZV1/ZV2 joaktivë përjashtohen
  edhe nga ricaktimi i instancave të reja gjatë pushimit të përgjegjësit.
  Pamjet dhe raportet që lexojnë
  detyrat sistemore trashëgojnë mungesën e instancave të fshira dhe të atyre
  që nuk krijohen; përkufizimet e modeleve/slotet ruhen për riaktivizim.

- Vijëzimet e pjesshme të ruajtura në PX JAV (`[[done]]`) duhen renderuar
  edhe në Preview gjatë redaktimit: butoni `Strike / Undo` te `Edit Note`
  përdor përzgjedhjen në textarea dhe `editDoneRanges`; vetëm `Save changes`
  ruan përmbajtjen me serializimin ekzistues. Cancel nuk dërgon ndryshimet.
  PATCH ekzistues i `plan_notes` sinkronizon titullin/markat e detyrave të
  lidhura, regjistron strike events dhe kalon kopjet aktive nga To Do në
  In Progress kur shtohet një strike i ri.
  Këto shenja duhen renderuar
  edhe në My View / Department Views për detyra që kanë nisur para ditës së
  zgjedhur, njësoj si PX Notes. Kontrollo veçmas Development, Graphic Design,
  Product Content, Finance dhe printimet: statusi Done nuk nënkupton vijëzim
  automatik të gjithë titullit. Common View, SHTYPI, 1H Reports dhe M1/M2/M3
  kanë renderues të veçantë të markave.
- Tabela Stafi në Realization ditor shfaq Due date / Deadline brenda listave të
  detyrave, pa kolonë afatesh: listat shfaqin vetëm titullin e detyrës; afatet e
  pambyllura kanë titull të kuq, pa etiketa, sfond apo vijë shtesë. `realization-table-items.ts`
  ruan edhe afatet që mungojnë te `realization_items`, duke i vendosur te statusi
  përkatës; ekstra të hapura shfaqen te Në progres / Të shtyra / Pa progres.
  Tabela ditore bashkon POSTPONED dhe NO_PROGRESS në kolonën Pa progres, duke
  ruajtur llojin origjinal dhe shënimin e theksuar `Shtyrë:` përpara titullit,
  të rreshtuar horizontalisht që shënimi të mos bjerë poshtë titullit. Tabela javore i
  bashkon numërimet e këtyre statuseve te plani dhe afatet me `combinePostponed`;
  shënimi shtyrë tregon nëngrupin. Kjo është paraqitje, pa ndryshuar metrikat,
  penalizimet apo konfirmimet. Hover-i Plan RLZ, detajet ditore dhe Excel-i
  ruajnë ndarjen origjinale; mos ndrysho `realizationTaskGroups` për bashkimin.
- Realization ditor shfaq detyrat sipas të njëjtave kategori si hover-i i Plan RLZ;
  kolonat pa detyra në personat e filtruar fshihen. Gjerësitë janë relative dhe
  komenti/vlerësimi përdorin pamje kompakte vetëm në këtë tabelë. Klikimi i
  detyrës hap datat Start/Due para dhe pas shtyrjes, autorin, arsyen dhe komentin;
  butoni i konfirmimit është brenda dritares. Datat Start rindërtohen nga auditimi
  për ditën e zgjedhur përmes API-së së historikut, pa rishkruar datat e detyrës.
  Konfirmimet për person/detyrë/ditë
  ruhen te `realization_task_confirmations`, me autorin, kohën dhe evidencën.
  Vetëm Laurent Hoxha dhe Diellza Veliu konfirmojnë ose heqin konfirmimin në API.
  Konfirmimi heq penalizimin, pa ndryshuar statusin, kreditet apo peshën e planit;
  ndryshimi i evidencës kërkon konfirmim të ri. Kontrollo edhe përqindjet ditore
  dhe javore, Kontrollin ditor RLZ, gjendjen pas mbylljes dhe Excel-in (fleta
  `Konfirmimet RLZ`). Aprovimi ekzistues i shtyrjes gjithashtu heq penalizimin.
- Te **M3 PIKAT**, për realizim nën 50% te DEV, GD dhe PCM, çdo përdorues
  me qasje në raport mund të shkruajë komentin. Fusha ruhet kur humb fokusin.
  API-ja verifikon përqindjen dhe ruan komentin sipas datës dhe departamentit.
  Nga 16:15, pyetjet e Discord shkojnë te Laurent Hoxha për DEV dhe Diellza
  Veliu për GD e PCM, në kanalet e tyre private të lidhura. Secili departament
  nën 50% me koment ende bosh ka pyetjen e vet. Përgjigjja në Discord plotëson
  të njëjtën fushë. Komenti i ruajtur mbetet i dukshëm edhe pas përditësimit
  të përqindjes. Kontrollo Discord M3, tabelën, pamjen e email-it dhe
  bashkëngjitjet HTML, Word, PNG dhe Excel.
- Taskat përdoren edhe nga M1/M2/M3 dhe PIKAT PËR RAP. Mos i përjashto këto
  vetëm sepse ndryshimi fillon në My View ose Common View. Përfshirja e taskut
  varet nga kategoria, data, personi dhe filtrat e raportit.
- M2 Post-Break shfaq **ARSYEJA** dhe **KOMENT** te **STATUSI I DET
  08:00/DEADLINE/DUE DATE SOT** nga Daily Report i My View për datën e raportit. Vlerat
  lidhen sipas ID-së së detyrës. Gjenerimi, preview-ja dhe daljet e dërgimit
  përdorin të njëjtën tabelë. M2 PIKAT ndan përzgjedhjen e detyrave dhe ka
  rrjedhën e vet për shpjegimet dhe komentet manuale.
  Te karta Discord M2 për detyrën AM/08:00/Deadline të pakryer, `Koment`
  kërkon arsyen nga lista dhe komentin për sqarimin ditor të personit,
  të cilin e lexojnë My View, M2 Post-Break, M2 PIKAT dhe seksionet përkatëse
  të M3. Përgjigjja PM ruhet veçmas. PO ruhet me një klikim dhe JO kërkon
  arsyen dhe komentin. Kontrollo që PO të ruajë sqarimin AM ekzistues.
  Karta PM në Discord M2 lexon rreshtin e parë jo bosh të titullit të
  detyrës. Kontrollo një titull me tre iniciale dhe një pikë të kryer në
  rreshtin pas tij. M2 PIKAT dhe M2 Post-Break kanë formatimin e tyre.
  M2 Post-Break përfshin edhe shënimet e mëparshme nga Discord. Ndryshimet
  manuale ruhen për secilën fushë në draftin
  e M2 Post-Break dhe kanë përparësi gjatë rifreskimit dhe rigjenerimit.
  Tabela Post-Break përfshin edhe detyrat 08:00 dhe Deadline Important AM
  nga data e fillimit deri në datën e afatit, përfshirë detyrat e kryera.
  Kolona PROGRESI shfaq statusin. Rreshtat 08:00 marrin ngjyrën e statusit
  dhe ruajnë kornizën e kuqe në M2 Post-Break dhe daljet e tij. Filtri në
  DUE DATE shfaq të gjitha detyrat, vetëm SOT ose datat e tjera së bashku.
  Vetëm qeliza DUE DATE me vlerën SOT ka sfond të kuq në M2 Post-Break
  dhe në daljet e së njëjtës tabelë. DISCORD 1H
  shfaq përgjigjet e 11:00 dhe 11:50 të datës së raportit për të njëjtën ID
  detyre dhe ruan ndarjen nga KOMENT. Pyetjet M2 në Discord përfshijnë
  detyrat e hapura 08:00 dhe Deadline Important AM vetëm në datën e afatit.
  My View në katër departamentet, Kontrolli ditor RLZ dhe Realization
  kërkojnë arsyen dhe komentin për detyrat 08:00 dhe Deadline AM që janë
  TODO në ditën e raportit. Për IN PROGRESS sqarimi kërkohet në datën e
  afatit. Për çdo detyrë TODO që merr pyetjen «Pse nuk ka progres sot?»
  Discord M3 kërkon arsyen nga lista para hapjes së formularit. Për PV dhe
  Planifikim javor, Discord M3 dhe My View e heqin fushën e komentit. Kur
  veprimi kërkon progresin ose datat e shtyrjes, Discord shfaq ato fusha.
  Përgjigjja
  ruhet në fushat e përbashkëta të sqarimit ditor. M3 PIKAT dhe
  tabela TODO e M3 End of Day marrin shpjegimet e reja të ditës në rifreskim.
  PV dhe Planifikim javor trajtohen si arsye me koment opsional edhe për
  detyrat në progres, shtyrjet dhe përmbledhjen e Realization.
  Kontrollo edhe
  pyetjet e ruajtura në Discord, datat para dhe pas afatit dhe të dhënat
  historike të lexuara nga M1/M2/M3 dhe eksportet e tyre.
  Te detyrat pa progres në M3 End of Day, 1H SHTYPI Nesër dhe M3 PIKAT,
  kontrollo arsyen dhe komentin ditor për çdo detyrë të tabelës, përfshirë
  komentet e veçanta të Discord M2 për detyrat e pakryera. Detyra me pauzë
  që mbulon datën e raportit përjashtohet nga tabela dhe nga pyetja përkatëse
  e Discord M3. Kontrollo draftin ekzistues, preview, emailin dhe eksportet.
  M2 PIKAT ruan përzgjedhjen AM/AM-PM për afatin e ditës.
  M2 Post-Break palos detyrat IN PROGRESS me konfirmim vazhdimi nga Discord,
  kur mungon një arsye ose sqarim tjetër M2. Butoni +/− vepron në ekran.
  Në ekran, Arsyeja ruhet nga lista brenda qelizës dhe Komenti kur fusha
  humb fokusin. Numri i rreshtit lidhet me ID-në e detyrës pas filtrit të
  mungesave. Preview-ja dhe dërgimi përdorin tekstin e ruajtur.
  MCP `get_report_task_explanations` lexon M2 Post-Break, M2 PIKAT dhe M3 PIKAT
  përmes `GET /task-explanations` te API-ja përkatëse e secilit raport.
  M2 Post-Break përdor gjeneruesin e tabelës së seksionit 8. M2 dhe M3 PIKAT
  përdorin rreshtat e raporteve përkatëse dhe zgjidhin arsyet e komentet me
  të njëjtat rregulla si eksportet. Pyetja e riorganizimit mbetet në nivel
  raporti. Për vazhdimin në PM, autori dhe koha vijnë nga auditi ose një
  përgjigje e identifikueshme e Discord. MCP `get_discord_m3_questions` lexon
  pyetjet sipas datës së raportimit pa ndryshuar gjendjen në Discord.
  Kontrollo po ashtu «A vazhdojnë detyrat në PM?»
  te M2 PIKAT, komentet manuale bosh, datat historike dhe filtrin e departamentit.
- Arsyeja «PAUZE» (`PAUSE`) përdor katalogun e përbashkët në My View,
  Daily RLZ, M2 Post-Break, M2 PIKAT, dialogun e shtyrjes dhe Discord M2/M3.
  Në M2 PIKAT → «Progresi i det me GA (AM)» ruhet te
  `progress_reason:{task_id}` në draft. Kontrollo rifreskimin, preview-n,
  emailin, eksportet dhe `GET /task-explanations`. Migrimi 0230 pranon kodin
  edhe në `task_daily_rlz_states`. Pauza e detyrës vendoset nga kontrolli
  i statusit.
- My View dhe Department me person të zgjedhur shfaqin ARSYEJA/KOMENT
  edhe për detyrat e hapura të progresit me GA në M2 PIKAT. Përzgjedhja
  ndjek të njëjtat kushte AM/AM-PM, datat dhe shenjën F ose detyrën personale
  të GA, duke përjashtuar WFE dhe DONE. Kontrollo PV, ruajtjen pa Discord
  dhe rifreskimin e progresit, shtyrjeve dhe detyrave të krijuara për sot
  në M2/M3 PIKAT. Shpjegimi i regjistruar te vetë ndryshimi i datës ka
  përparësi te rreshti i shtyrjes. Përgjigjet e slotit 1H, vazhdimit PM
  dhe planit të nesërm kanë identitete të veçanta nga shpjegimi ditor RLZ.
- Në tabelat e ekranit të Development, Graphic Design, Product Content dhe
  Finance, kolona ARSYEJA / KOMENT vendos arsyen sipër komentit. Kontrollo
  My View, filtrin e personit, redaktimin dhe gjendjen vetëm për lexim.
  Kontrollo formatet e veçanta të printimit, Excel dhe M2/M3 kur ndryshojnë
  fushat e ruajtura.
- Discord 1H dërgon vetëm ftesë për takimin në slotet 10:00, 11:00 dhe
  14:20 kur personi ka detyrë të hapur në slot. Kartat e pyetjeve dhe
  rikujtimet vetëm për ndjekje në 11:50/16:00 nuk dërgohen. Kontrollo
  orarin në faqen Discord dhe që nuk krijohen përgjigje artificiale.
  Historiku i përgjigjeve lexohet nga Mira, M1, M2 Post-Break dhe eksportet
  e lidhura. Mira Host, 1H Reports dhe dërgimi i pyetjeve M2/M3 kanë
  rrjedha të veçanta nga ftesat.
- Daily Report në My View (Development, Graphic Design, Product Content,
  Finance) ruan PO/JO te «Vazhdon në PM?» për përgjegjësin dhe datën e sotme.
  API-ja ripërdor përzgjedhjen PM të M2 dhe përjashton detyrat sistemore.
  M2 PIKAT, preview, email dhe eksportet lexojnë të njëjtën zgjedhje me
  Discord; te detyra me disa përgjegjës JO ka përparësi në raport.
  Përgjigjja nga Daily Report nuk mbishkruan komentet dhe shfaqet edhe në
  kartën ekzistuese Discord të atij përgjegjësi. Dërgimi automatik dhe raporti
  personal në Discord e anashkalojnë pyetjen PM për të njëjtën detyrë,
  përgjegjës dhe datë. Karta AM ruan pyetjet e saj dhe paraqet zgjedhjen PM
  të ruajtur. Kontrollo përgjigjen para dërgimit dhe pas përgatitjes së
  pyetjes, llogaritë pa Discord dhe ndryshimin e zgjedhjes.
  JO në My View dhe në kartën M2 të Discord kërkon arsyen nga lista e Daily
  Report dhe komentin. Të dy ruhen për personin dhe datën në të njëjtën
  përgjigje dhe shfaqen në kolonën
  përkatëse të M2 PIKAT, në preview, email dhe eksporte. Kontrollo që
  anulimi të mos ruajë JO dhe komentet Discord të ruhen kur përgjigjet
  nga My View dhe Discord bashkëjetojnë në detyrat e përbashkëta.
- Pyetja M3 në Discord «A vazhdon nesër?» dhe konfirmimi përmbledhës i
  detyrave të nesërme janë hequr. Kontrollo dërgimin automatik, raportin
  personal dhe hapjen e kartës së vjetër. Pyetjet për slotin 1H të nesërm
  vazhdojnë. Kolona VAZHDON? hiqet nga tabelat HV/DV/GA të M1 Start of Day,
  N-DET HV te M3 End of Day dhe pamjet Nesër te Finance dhe Admin Tasks.
  Komentet e ruajtura paraqiten edhe në tabelat, preview, email dhe
  eksportet përkatëse, përfshirë draftet e vjetra.
- M2 në Discord lidh kartën AM të pambyllur me përgjigjen PM për të njëjtën
  detyrë/person/ditë. Vazhdimi AM→PM nuk ndryshon periudhën apo datat e taskut;
  ruhet në pyetjen PM dhe shfaqet edhe në M2 PIKAT/email/eksport. Mbyllja kalon
  përmes komandës normale të taskut; shtyrja përmes konfirmimit të Diellzës.
  `Po për të gjitha` në kartën M2 · PM ruan PO për pyetjet PM të hapura të
  të njëjtit person dhe të së njëjtës ditë. Kontrollo që zgjedhjet, komentet dhe
  shtyrjet ekzistuese të ruhen, kartat e Discord të rifreskohen dhe zgjedhjet
  të pasqyrohen te Daily Report në My View dhe te M2 PIKAT e daljet e tij.
  Butoni AM `Vazhdon në PM` ruan PO direkt. `Nuk vazhdon në PM` kërkon
  arsyen nga lista dhe komentin, që ruhen te përgjigjja PM dhe shfaqen në
  M2 PIKAT, preview, email dhe eksporte. Kontrollo kartat e vjetra,
  ridërgimin pa dublime, formularët e vjetruar dhe kalimin nga JO në PO.
- Common View dhe SHTYPI përdorin burim të përbashkët të dhënash, por kanë
  paraqitje të veçanta. Një ndryshim në JSX/CSS të Common View nuk ndryshon
  automatikisht HTML-in, emailin apo bashkëngjitjet e SHTYPI.
  Në Common View dhe Weekly Planner, etiketa COM dhe ikona e komentit lexojnë
  përparimin e përgjegjësve nga `/marker-comments?scope=all&include_done=true`.
  Kontrollo dy përgjegjës me vetëm njërin që e ka lexuar, pastaj të dy, dhe
  ndryshimin e tekstit pas leximit. Pamjet e ruajtura dhe printimi i ditës së
  ardhshme nga Common View përdorin paraqitjen e tyre.
- Skeda Nga Mira te Simbolet dhe komentet (`/comments?tab=mira`) lexon propozimet
  e Mira Zhvillim dhe përdor të njëjtën zgjedhje/ruajtje si Mira → Takimet.
  Kontrollo folësin, datën, lidhjen te fragmenti, filtrat e gjendjes,
  faqosjen dhe përditësimin në Task Details, Daily Report, Realization e Excel
  pasi një propozim lidhet. Kontrollo edhe hapjen e lidhjeve të vjetra te Simbolet.
- **Mira → Propozimet** mbledh në tabelë propozimet 1H dhe ZHVILLIM
  për të gjitha datat, me filtra për datën, gjendjen dhe llojin e takimit.
  ZHVILLIM ruan lejet dhe zgjedhjen e detyrës si te Komente → Nga Mira.
  Lidhjet nga M2/M3 PIKAT hapin propozimet 1H në datën e raportit. Mira lidh
  detyrën nga citimi i përgjigjes ose pyetjes së afërt,
  lista e folësit dhe sloti i datës. Rastet pa lidhje të mbështetur nuk
  shfaqen. Detyra dhe përditësimi aprovohen bashkë te lista ose te rreshti në
  M2/M3 PIKAT. Përdoruesit e kyçur mund të shohin, aprovojnë ose heqin
  propozimet 1H në të gjitha departamentet. Arsyeja, komenti dhe vazhdimi PM përdoren si plotësim i
  fushave boshe, me përparësi për përgjigjet e ruajtura në raport.
  1H dhe ZHVILLIM verifikojnë citimin, referencën dhe vlerën për raportim në
  një kalim të dytë. Demonstrimet e ndërfaqes dhe referencat e përgjithshme
  përjashtohen. Komentet e miratuara më parë mbeten të arritshme.
  Kontrollo M2 Post-Break, M3 Meetings Report, Task Details, Daily Report,
  Realization ditor/javor dhe Excel-in ditor, si edhe preview, emailin,
  eksportet e PIKAT dhe kufirin e aprovimit për raportet e dërguara.
- Simbolet dhe komentet (`/comments`) lexon `/marker-comments` për datën
  e komentit dhe statusin e detyrës. «Të miat» dhe «Të gjitha» shfaqin edhe
  komentet e detyrave Done, me etiketën Done pranë titullit. Kolona KOMENTI
  shfaq komentin aktual dhe historikun COM nga titulli i ruajtur i detyrës.
  Kontrollo leximin dhe diskutimin pas mbylljes. Numëruesit e njoftimeve
  aktive vazhdojnë të përdorin filtrin për detyrat e hapura.
  Data e shtimit ruhet veç datës së përditësimit. Komentet e
  vjetra pa datë origjinale shfaqin datën e përditësimit. Filtri
  “Çdo përdorues” te “Të gjitha” përputh autorin ose marrësin sipas ID-së.
  Filtri në kolonën “NGA” shfaq inicialet, përputh autorin sipas ID-së dhe
  ruhet në URL si `author`.
  PX Notes lidh te “Të gjitha”; shiritat e njoftimeve dhe dialogu i përbashkët
  i komenteve përdorin gjendjen dhe datën e përditësimit të listës bazë.
  Lista e ekipit dhe numëruesi në PX Notes rifreskohen drejtpërdrejt nga
  ndryshimet e simboleve, leximi dhe njoftimet. Kur skeda është e dukshme,
  “Të gjitha” kontrollon çdo 5 sekonda, ndërsa numëruesit kontrollojnë
  çdo 10 sekonda. Rifreskimet e një pamjeje nuk mbivendosen.
  Te “Të miat” dhe “Të gjitha”, komentet dhe rreshtat me vetëm simbol
  renditen bashkë nga data më e re te më e vjetra sipas “SHTUAR MË”.
  Butoni “GA së pari” vendos në krye të gjithë rreshtat e autorit GA,
  duke ruajtur rendin sipas datës brenda secilit grup.
  Kolonat “AKTUALISHT” dhe “PARA”
  shfaqin përkatësisht simbolin aktual dhe atë të mëparshëm. “PARA” lexon
  kalimin e fundit që ruhet në `task_marker_comment_inbox.previous_symbol`.
  Vlera bosh shfaqet si “Pa simbol”, ndërsa `NULL` si “Pa të dhëna”.
  Raportet dhe eksportet lexojnë simbolin dhe tekstin nga të dhënat e detyrës.
- Kolona DISK te Simbolet dhe komentet ruan diskutimin e komentit aktual.
  Secili përdorues i kyçur mund ta shënojë ose ta rihapë komentin nga tabela.
  Simboli i detyrës dhe filtrat e tij mbeten aktivë edhe kur komenti është
  diskutuar. Leximi mbetet konfirmim i veçantë për përgjegjësit.
  Kontrollo My View në Development, Product Content, Graphic Design dhe Finance,
  ku rreshti mbetet i dukshëm në ekran. Kontrollo Common View, Department Views,
  kërkimin, njoftimet, Task Details, planifikuesit, PX Notes (simbolet e
  detyrave të lidhura), eksportet, SHTYPI Sot/Nesër, 1H Reports, M1/M2/M3
  dhe M1/M2/M3 PIKAT. M1 «A KA KOMENTE NE PF?» lexon ngjarjet e komenteve
  dhe kërkon filtër të veçantë. Kontrollo edhe PrimeFlow MCP dhe Discord Task
  Deliveries. Një tekst i ndryshuar riaktivizon komentin dhe leximi fillon
  nga e para. Redaktimi vetëm i simbolit e ruan gjendjen e diskutimit.
  Shënimi si diskutuar e mban rreshtin COM në titullin e detyrës. Komenti i
  radhës merr datë të re dhe shtohet menjëherë poshtë titullit, para historikut.
  Ndryshimi i komentit aktiv zëvendëson rreshtin e tij.
  Pas ruajtjes, Development, Graphic Design, Product Content dhe Finance
  rilexojnë titullin e ruajtur përmes rifreskimit të përbashkët të detyrave. Te detyrat e lidhura
  me PX Notes ose PX JAV, pamja e zgjeruar shton rreshtat COM poshtë titullit
  pa i shkruar në shënimin burimor. Kontrollo historikun, kopjet, mungesën e
  dublimeve dhe vijëzimin e detajeve të shënimit. PX Notes kërkon historikun
  nga `/tasks/by-ga-notes/summary` dhe shfaq rreshtat COM në listë, Print dhe
  redaktues edhe kur detyra nuk ka simbol aktiv. Eksporti Excel përdor tekstin
  e shënimit. PX JAV ka seksionin e vet «Historiku i komenteve».
  Në SHTYPI Sot/Nesër, historiku hapet nga dialogu i komentit në preview.
  Tabela e raportit dhe eksportet e SHTYPI vazhdojnë të lexojnë komentin aktiv.
  Raportet historike të ngrira dhe email-et e dërguara ruajnë kopjen origjinale.
- Ruajtja vetëm e komentit te SHTYPI Sot/Nesër dhe te redaktuesi i përbashkët
  i taskave përdor `/tasks/{id}/one-h-marker-comment`. Komenti ruhet për
  kopjet aktive që kanë simbol, edhe kur simbolet ndryshojnë. Kur asnjë
  kopje nuk ka simbol, komenti ruhet te tasku i zgjedhur. Kontrollo
  Simbolet dhe komentet, Common View, My View në Development, Graphic
  Design, Product Content dhe Finance, Task Details, PX JAV, 1H Reports
  dhe panelet M1/M2/M3. Raportet e gjeneruara dhe eksportet lexojnë komentet
  e ruajtura te taskat, ndërsa raportet e ngrira përdorin snapshot-in.
- PrimeFlow MCP liston komentet personale dhe versionin aktual të komenteve
  te simbolet për detyrat 1H. Gjendja `new` ose `seen` ruhet për llogarinë
  e asistentit dhe për versionin e komentit. Kontrollo Task Details dhe
  Simbolet dhe komentet për të njëjtin tekst, si edhe njohjen e komenteve
  të redaktuara si të reja. Njoftimet dhe konfirmimet e përgjegjësve përdorin
  `task_marker_comment_inbox`. M1 «A KA KOMENTE NE PF?» përdor historikun
  `task_symbol_comment_events`, përfshirë komentet e ruajtura pa simbol.
  SHTYPI dhe tabela për nesër në M3 lexojnë komentin aktiv të detyrës.
- `GET /api/tasks` dhe `GET /api/tasks/{id}` (edhe MCP `list_tasks` dhe
  `get_task`) kthejnë `frequency` dhe `days` të shabllonit për detyrat sistemore
  (`task_template_schedule.py`); `3_MONTHS` del `QUARTERLY`, `6_MONTHS`
  `HALF_YEARLY`. Faqja ASISTENTI GA i lexon. Kontrollo që shablloni i ndryshuar
  të shfaqet menjëherë te detyrat e tij.
- `ga_agenda` dhe `get_tasks_today` lexojnë komente me autor dhe kohë nga
  detyrat, GA, M1/M2/M3 dhe Discord 1H. Kontrollo që kopjet e komenteve të
  raporteve në komentin personal të mos shfaqen dy herë. Verifiko të njëjtat
  burime te Task Details, Simbolet dhe komentet dhe raportet përkatëse.
- SHTYPI Today dhe Tomorrow ndajnë komponentin dhe gjeneruesin bazë, por kanë
  dallime në data, gjenerim dhe historik. 1H Reports ka gjenerues tjetër.
  Mungesa ose PV tërëditore (08:00–16:00) përjashton detyrat nga gjenerimi i ri
  i 1H Reports në çdo slot, preview, email dhe eksportet Word/PNG/TXT, përfshirë
  përmbledhjen DET ME GA. Detyrat e përbashkëta mbeten për përgjegjësit e
  pranishëm; mungesat e pjesshme nuk i fshehin. Kontrollo edhe fallback-un
  `tasks` kur `oneH` mbetet bosh. Snapshot-et historike ruajnë përmbajtjen
  e gjenerimit origjinal; Common View dhe të dhënat e taskut nuk ndryshojnë.
- Formularët New Note në PX Notes dhe PX JAV plotësojnë automatikisht modelin
  `DL`, `AM/PM`, `LL` dhe `SIMBOLI` për GA. Për llogaritë e tjera, `Show note fields`
  shton fushat që mungojnë pas tekstit të draftit. `Undo note fields` heq fushat
  e shtuara që janë ende bosh. Pas ruajtjes, drafti i ri
  kthehet te gjendja fillestare e llogarisë. Kontrollo shtimin me tastierë,
  ruajtjen me dhe pa fusha dhe validimin e modelit pa tekst. Printimi, Excel-i,
  1H Reports, After Break, M1 PIKAT dhe raporti javor PX JAV lexojnë tekstin e
  ruajtur. Kontrollo edhe krijimin e detyrës nga shënimi në të dy formularët.
- Te New Note në PX Notes, kontrollo që titulli bëhet me shkronja të mëdha
  gjatë shkrimit, diktimit të thjeshtë dhe diktimit me Mira. Teksti pas
  rreshtit të titullit ruan shkrimin normal, përfshirë fushat e modelit.
  Printimi dhe eksportet përdorin titullin e ruajtur. Formulari i PX JAV
  përdor formatimin e vet.
- PX Notes dhe PX JAV lidhen me taskat përmes origjinës së Note dhe paketave
  Note–Task. Kontrollo edhe taskat për secilin përgjegjës, afatet dhe markerat.
  PX Notes lexon `/plan-notes?converted_to_task_only=true`: përfshin shënimet
  me flamurin e konvertimit ose me detyrë aktive të lidhur, edhe kur flamuri
  është i pasaktë. `EXISTS` shmang përsëritjen për disa përgjegjës; nuk krijohet
  GaNote ose detyrë e dytë. Printimi përdor tabelën e PX Notes; Excel-i ka
  endpoint më vete (`/exports/ga-notes.xlsx`) dhe lexon edhe këto PX JAV përmes
  të njëjtit filtër në server. Lista e zakonshme e PX JAV dhe raportet e tjera
  ruajnë filtrat e tyre.
  Filtri `Task assignee` i PX Notes përdor përgjegjësit e kolonës `PER` për
  detyrat nga të dy burimet. Zgjedhja vlen vetëm për tabelën në ekran.
  Në PX Notes, “Të miat” kufizon vetëm tabelën në ekran te shënimet që presin konfirmimin personal. Pas tikut hiqe rreshtin edhe kur kolegët ende nuk kanë konfirmuar. Printimi dhe Excel ruajnë filtrat e mëparshëm.
- Takimet externe/interne mund të kenë pjesëmarrës të përbashkët, përsëritje,
  statuse sipas datës dhe taska PARA/PAS ose përgatitjeje. Kontrollo këto lidhje
  edhe kur ndryshon ose anulohet takimi. 1H Reports preket nga taskat përkatëse,
  pa qenë domosdoshmërisht një tabelë e plotë takimesh.
- `ALL` te krijimi i TAK INT në Common View ruan departamentin e takimit dhe
  cakton stafin aktiv nga të gjitha departamentet si pjesëmarrës individualë.
  `all_participants` ruan zgjedhjen për shfaqje. Ndryshimi manual i listës e
  heq etiketën, ndërsa ndryshimi vetëm i kujtesës e ruan. Kontrollo Common View
  (lista, detajet, printimi dhe Excel), Takimet, Admin Tasks (GA Time Table,
  pamja javore dhe Excel), tabelat ditore të Development,
  Graphic Design dhe Product Content në Department dhe My View, raportet
  M1/M2/M3, BZ të fundit të javës dhe SHTYPI Today/Tomorrow. Filtrat dhe
  kujtesat përdorin ID-të individuale të pjesëmarrësve. Finance nuk përdor
  tabelën ditore të takimeve.
- Meeting Scheduler krijon TAK EXT manual përmes `POST /meetings`, me emër,
  interval, pjesëmarrës dhe link opsional, pa krijuar automatikisht event/ftesë
  Microsoft ose TAK INT. Vetëm kontrolli i këtij formulari dërgon
  `conflicts_as_warnings=true` te `/meeting-scheduler/validate`: mbivendosjet
  PrimeFlow, 1H dhe Microsoft paralajmërojnë dhe lejojnë “Shto gjithsesi”.
  Datat në të kaluarën dhe të dhënat e pavlefshme mbeten gabime. Common View
  nuk dërgon këtë opsion dhe ruan validimin e mëparshëm, ashtu si kërkesat me
  aprovim. Profilet e orarit janë opsionale dhe nuk përzgjidhen automatikisht.
- Intervali i planifikuar i takimeve externe nga kalendari formohet nga
  `calendar-meeting-time.ts` në frontend dhe `calendar_meeting_time.py` në backend.
  Kontrollo Common View (ditore/javore, lista/detaje, fallback dhe printim), të tri
  Department Views/My View dhe printimet e tyre, katër faqet Projects,
  Meeting Scheduler dhe Admin Tasks (tabela GA e merr nga API-ja Common View),
  tabelën `DailyReportMeetingsTable`, M1/M2/M3 dhe SHTYPI Today/Tomorrow
  (HTML, Excel, PDF dhe PNG). API-ja Common View dërgon intervalin në `time`;
  renditja dhe kontrollet e konfliktit vazhdojnë nga fillimi. Kur mungon mbarimi,
  ruhet vetëm fillimi. Shënimi i ditës `(+1d)` nuk shfaqet. Tabelat e takimeve
  në SHTYPI (HTML/Excel/Word/PNG), raportet M1/M2/M3 dhe tabela ditore e
  departamenteve kanë kolona `PREJ` dhe `DERI`, me vijë ndarëse; pa orë mbarimi,
  `DERI` mbetet `-`. Snapshot-et historike ruajnë përmbajtjen që kishin në gjenerim.
  Në SHTYPI, etiketat CAL/MANUAL vendosen te celula e emrit të takimit në HTML,
  Excel, Word dhe PNG. Mbajtur/Anuluar vendosen nën orën te PREJ; DERI mban
  vetëm orën e mbarimit. USER është kolona e fundit pas titullit. Tabela ditore në
  Department Views/My View e ka Personat në fund.
- Shënimet e takimeve (`meeting_notes`) dalin te PX Notes vetëm kur dërgohen
  ose bashkohen; statusi i tyre ruhet manualisht në `manual_status`, veçmas
  nga taskat e Note-s PX (`ga_note_origin_id`). Bashkimi në PX përdor numra
  `1.`, `2.`, `3.` sipas rendit të përzgjedhjes. Renderuesi i PX Notes ruan
  numrin e shkruar edhe kur përgjigjet ose rreshtat bosh ndërpresin listën.
  Përmbajtja e bashkuar më parë nuk rishkruhet. Regjistrimi i lidhur
  me takim krijon shënim takimi edhe kur konfirmohet detyra nga propozimi AI.
- Faqet e përbashkëta janë opsionale dhe grupohen sipas `meeting_clients`,
  me faqe pa klient për takimet e pavarura nga klientët. `meetings.note_page_id`
  lidh takimin me faqen; një takim periodik përdor të njëjtën faqe për çdo
  seancë. Faqja lexon shënimet e takimeve të lidhura, me `meeting_id` dhe
  `occurrence_date` të origjinës. `meeting_note_changes` ruan seancën, autorin
  dhe fushat e ndryshuara për redaktimet nga faqja e përbashkët. Kontrollo
  Takimet, kolonën e faqes, kërkimin sipas faqes, filtrin e klientit,
  lidhjet e datave, një takim pa faqe dhe ndryshimin
  e klientit. Historia e projektit vazhdon ta përdorë `project_id`. Verifiko
  shënimet nga Regjistrimet dhe rregullin e bashkimit në PX për një takim të
  vetëm. Raportet dhe eksportet vazhdojnë të lexojnë orarin dhe statusin e
  seancës nga burimet ekzistuese.
- Hyrjet e protokollit për takimet e lidhura hapin faqen e përbashkët me
  të gjitha datat dhe statuset. Kjo vlen nga Takimet, Regjistrimet, Weekly
  Planner Short, Historia e projektit dhe lidhjet e protokollit nga GA, M3
  dhe MCP. Një lidhje e vjetër me datë mund të identifikojë faqen e caktuar
  posaçërisht për atë seancë. Filtrat e faqes nisen pa datë. Ndryshimi i
  statusit ruan pikën e përbashkët dhe historikun e seancës kur ka kontekst.
  Veprimet e një seance të zgjedhur hapen brenda faqes. Kontrollo lidhjet e
  posaçme për BZ ME dhe detajin e takimeve pa faqe.
- Seritë javore përdorin faqen e përbashkët sipas titullit dhe klientit,
  ose sipas titullit, departamentit dhe llojit për takimet pa klient.
  Migrimi 0247 përfshin takimet me përsëritje javore dhe takimet me
  `Weekly` në titull (p.sh. importet nga Outlook), duke toleruar hapësirat,
  nënvizat dhe shkronjat e mëdha e të vogla. Ruaj lidhjet ekzistuese,
  zgjedhjet ose shkëputjet manuale dhe përzgjedhjet në nivel seance.
  Kontrollo listën Takimet, shënimet dhe datat në faqen e përbashkët,
  detajet e seancave dhe lidhjen te Regjistrimet. Historia e klientit
  përdor identifikimin nga projekti.
- Shiriti i datave në detajin e takimit lidh seancat nga e njëjta faqe
  shënimesh dhe respekton faqen e zgjedhur posaçërisht për një seancë.
  Kalimi te një seancë tjetër hap pikat e trajtuara atje me vlerat e sotme
  të fushave. Historiku ekzistues mban seancën dhe emrat e fushave të ndryshuara.
- **Generate Session Summary** mund të nisë analizën e regjistrimit të asaj
  seance dhe ta vendosë përmbledhjen në pritje të transkriptit. Worker-i
  vazhdon edhe pas mbylljes së faqes. Kontrollo autorizimin, datën e
  regjistrimit, riprovimin me gjuhën fillestare dhe rrjedhën te Regjistrimet,
  BZ ME dhe emaili i Asistentit GA.
- Përmbledhja e seancës shfaq pika të hapura dhe përgjigje kryesore si lista
  të shkurtra në Shqip dhe English. Kur këto mungojnë, shfaq pikat e diskutuara.
  Ikona e citimit në përmbledhje dhe në kolonën Answer hap audion dhe tregon
  kohën me maus ose me fokus të tastierës. Kolona Answer shfaq një
  pikë për gjetje nga transkripti dhe lejon rishikimin para ruajtjes së
  përgjigjes. Kontrollo filtrimin sipas ID-së
  së takimit dhe datës kur faqja ndahet nga disa seanca. BZ ME ruan kontrollin e
  vet, ndërsa Asistenti GA dhe M3 Control MCP lexojnë përmbledhjen e ruajtur.
- Në detajin e takimit, përzgjedhja e pikave është në kolonën e fundit.
  Veprimet e përzgjedhjes shfaqen poshtë djathtas dhe mbeten të dukshme
  gjatë lëvizjes në tabelë.
  Për TAK EXT me qasje te BZ ME, sugjerimet për detyrë ekzistuese mbledhin
  detyrat e hapura të të gjithë përgjegjësve të pikave. Projekti dhe data e
  seancës përcaktojnë renditjen. Kërkimi sipas titullit ose ID-së kërkon te
  detyrat aktive. Pikat e lidhura shtohen me etiketën “Nga Takimet” nën COM
  dhe pasqyrohen te shpërndarja e BZ ME. Kontrollo riprovimin, ndryshimin
  paralel të titullit, dërgimin në PX Notes, kopjet e PX Notes/PX JAV dhe
  pamjet që lexojnë titullin, përfshirë Task Details, Common View, Department
  Views, My View, Finance, 1H SHTYPI Today/Tomorrow dhe M1/M2/M3.
- Protokolli i takimeve rendit faqet sipas klientit dhe ka filtra për klientin
  dhe faqen. **+ Klient** dhe **+ Faqe** i krijojnë veçmas nga takimi.
  Faqja e re mund të ketë klient dhe nis pa takime. Te **Takimet**, numri hap
  një listë të shkurtër me datat dhe regjistrimet. Lista, cilësimet dhe
  përzgjedhësi rendisin takimet nga data dhe ora më e hershme, me takimet
  pa datë në fund. Veprimet individuale janë
  te **Cilësimet e takimeve** poshtë listës.
  **Zgjidh takimet** lidh disa takime të të njëjtit klient me një
  ruajtje dhe tregon faqen ekzistuese para zhvendosjes. Pas ruajtjes hapet
  lista me të gjitha takimet e lidhura poshtë faqes përkatëse. Takimet pa faqe
  grupohen te klienti i tyre. Kur hapet lista e protokollit, titulli i njëjtë
  i faqes ose i një takimi të lidhur e cakton automatikisht faqen kur
  përputhja është unike. Emri ose shkurtesa mund të identifikojë klientin.
  Përputhjet vetëm nga ritmi javor/ditor mbeten sugjerime te **Lidh takime të tjera**,
  poshtë listës së zgjeruar. Kontrollo titujt me prefiksin PX, dy klientë
  ose dy faqe për të njëjtin klient dhe shkëputjet manuale. Ndryshimi individual i klientit ose faqes
  përdor API-të e detajit. Kur takimi ka faqe, shkëputja i paraprin ndryshimit
  të klientit. Kontrollo titujt identikë me data të ndryshme, faqen e
  përbashkët pas ruajtjes dhe lidhjen e takimit nga Regjistrimet.
- Faqja e përbashkët dhe detaji i takimit përdorin `MeetingSessionDetail`.
  Kontrollo seancën aktive sipër formularit veçmas nga filtrat e tabelës.
  `MeetingNoteForm` përdoret edhe te Historia e klientit dhe te lista e
  detaji i Regjistrimeve. Provo dy seanca me të njëjtin titull, Ctrl+V,
  pyetjen dhe kthimin nga regjistrimi te data e saktë. Pika e shkruar
  në këtë formular është manuale edhe kur hapet nga një regjistrim.
- Në faqen e përbashkët, pikat redaktohen direkt në tabelë, ndërsa lapsi
  hap formularin e një pike. Ruajtja
  përditëson historikun e seancës së filtruar ose të origjinës së pikës.
- Shënimi / pyetja dhe vendimi redaktohen direkt në `NotesTable`, si te seanca e takimit ashtu edhe
  te Historia e klientit, me Ruaj/Anulo. PATCH dërgon vetëm `content` ose `answer`;
  teksti i shënimit nuk mund të ruhet bosh dhe lloji Pyetje/Shënim ruhet. Vendimi
  përfshihet në dërgimin/bashkimin e ardhshëm në PX Notes, por ndryshimi nuk
  përditëson kopjen që është dërguar tashmë në PX Notes.
  Kolona shqip e `answer` quhet “PËRSHKRIMI / PËRGJIGJA”; formulari dhe fusha
  direkte përdorin të njëjtin emërtim. Anglishtja përdor “QUESTION / CASE” dhe “ANSWER”;
  teksti i dërgimit në PX mbetet më vete.
  `NotesTable` ka buton fshirjeje direkt në rresht, si te seanca ashtu edhe te
  Historia e klientit, me konfirmim dhe DELETE ekzistues të `meeting_notes`.
  Hiqet nga lista/përzgjedhja vetëm pas suksesit; gabimi ruan rreshtin.
  Bashkëngjitjet e shënimit fshihen sipas API-së ekzistuese; kopjet në PX Notes
  dhe detyrat e tyre nuk fshihen. Butoni shfaqet kur konsumatori ofron `onRemoved`.
- Ngjyrat dhe etiketat e statuseve te shënimet e takimeve kanë disa burime:
  Statusi i shënimit ruhet manualisht në `MeetingNote.manual_status` me PATCH
  të shënimit, edhe pa detyra të lidhura. Seanca, Historia e klientit, numëruesit
  e listës dhe filtrimi i shënimeve Done përdorin këtë fushë. Statuset e detyrave
  normale/PX Notes nuk ndryshohen dhe nuk përcaktojnë statusin e shënimit.
  Kolona DATA E SEANCËS / SESSION DATE e `NotesTable` tregon
  `note.occurrence_date` të seancës së origjinës, me datën `note.created_at`
  poshtë saj sipas zonës kohore të PrimeFlow. E shfaqin detaji i takimit,
  faqja e përbashkët dhe Historia e klientit.
  Kontrollo edhe pikat e bartura nga seancat e mëparshme dhe lidhjet e regjistrimit.
  `meeting-notes.ts` / `NotesTable` përdoren te seanca dhe Historia e klientit;
  `StatusLegend` përdoret edhe te lista. Lista ka `CountChip`, seanca numëruesit
  e vet dhe Historia e klientit `chips` më vete. Kontrollo secilin para ndryshimit
  të DONE ose WFE/WAITING; ndryshimi i një numëruesi nuk përhapet automatikisht.
  Këto stile nuk përdoren nga raportet ose eksportet e detyrave.
- Gjuha e takimeve lidhet me llojin: tab-i External te lista `/meetings`,
  detajet e takimit ekstern, shënimet, redaktimi, klienti dhe legjenda përdorin
  anglishten përmes `meeting-notes-language.ts`. Historia e klientit përdor
  anglishten për seksionet eksterne dhe për filtrat/titullin kur të gjitha
  takimet e historisë janë eksterne. Interne/trajnime ruajnë shqipen; titujt,
  klientët dhe përmbajtja e shkruar nuk përkthehen. Sidebar, Meeting Scheduler,
  Regjistrimet dhe teksti i dërgimit në PX janë ndërfaqe më vete, pa ndryshim
  gjuhe nga ky rregull; nuk ndryshojnë API-të, taskat, raportet ose eksportet.
- Detajet e takimit grupojnë pranë titullit klientin, zgjedhjen e faqes së
  përbashkët dhe veprimet për krijimin dhe hapjen e saj. Datat e plota të
  seancave janë në rreshtin poshtë këtij grupi.
  Në hapjen e një takimi EXTERNAL, `collapseForPage` në `SidebarProvider`
  mbyll sidebar-in vetëm për atë faqe. Sidebar dhe Topbar lexojnë të njëjtën
  gjendje; përdoruesi mund ta rihapë manualisht. Preferenca në localStorage
  mbetet e paprekur dhe gjendja e zakonshme rikthehet kur largohet nga faqja.
  Takimet interne, lista, Historia e klientit, Regjistrimet dhe raportet nuk
  e aktivizojnë këtë sjellje.
  Zgjedhja/heqja e klientit ruhet direkt me PATCH; klienti i ri ruhet në blur/Enter
  pasi shkruhet emri. Gjatë ruajtjes fusha çaktivizohet; dështimi i zgjedhjes
  rikthen vlerën e ruajtur. `MeetingClientPicker.onCommit` është opsional:
  Meeting Scheduler ruan sjelljen ekzistuese të ruajtjes gjatë krijimit të takimit.
  Shiriti poshtë titullit bashkon datën e seancës, shigjetat për seancën e
  mëparshme dhe të radhës, historikun e regjistrimeve dhe nisjen e regjistrimit.
  Zgjedhja e datës përfshin seancat e takimit dhe ato të lidhura nga faqja e
  përbashkët. Menuja “Regjistrimet” hap regjistrimet e takimit aktual, me
  seancën e zgjedhur në fillim dhe datat e tjera nga më e reja te më e vjetra.
  Regjistrimet e hapura nga menuja, shënimet ose citimet kthehen te pikat e
  seancës nga e cila u hapën, edhe kur regjistrimi i përket një date tjetër.
  “Nis regjistrimin” hap Regjistrimet me `meeting_id` dhe datën aktive.
  Kontrollo lidhjet e regjistrimeve dhe menunë në ekran të ngushtë.
  Seksioni “Meeting details” / “Detajet e takimit” dhe opsioni për të shënuar
  si trajnim janë hequr nga kjo faqe. Kjo nuk ndryshon `is_training` të takimeve
  ekzistuese, API-në përkatëse ose krijimin si trajnim te Meeting Scheduler.
  Numërimet e statuseve gjenden poshtë tabelës, pranë legjendës. Në seancë legjenda tregon
  vetëm burimin manual/regjistrim (`withStatuses={false}`); statuset shfaqen
  vetëm te numërimet me ngjyra, pa përsëritje dhe pa shtyrje në skajin e djathtë.
  Lista dhe Historia e klientit ruajnë legjendën ekzistuese. Kjo paraqitje vlen për
  interne dhe eksterne; Historia e klientit ndan vetëm etiketat/tabelën, jo
  këtë krye. Formulari i klientit ruan hapësirë për krijimin e klientit të ri
  dhe gabimet pa lartësi fikse.
  Formulari i shënimit të ri është sipër tabelës, si fushë me disa rreshta,
  sfond të bardhë, pa etiketë të
  dukshme “Shënim i ri”; emri i qasshëm ruhet për lexuesit e ekranit.
  Kjo fushë krijimi është vetëm te seanca e takimit, jo te Historia e klientit.
  Tabela e seancës shfaq shënime manuale dhe nga regjistrimi. Për takimet me
  faqe të përbashkët, historiku i plotë hapet nga ajo faqe dhe lidhjet e seancave
  hapin pikat e trajtuara në datën përkatëse. Filtri “Pikat e takimit” te
  detaji, faqja e përbashkët dhe Historia e klientit shfaq të gjitha, vetëm
  të hapurat ose vetëm të mbyllurat. Pika është e mbyllur kur ka `is_closed`
  ose statusin `DONE`. Zgjedhjet TODO, IN PROGRESS, WFE/WAITING dhe DONE
  përputhen me statusin e ruajtur të pikës. Filtri respekton seancën e zgjedhur
  dhe, në Historinë e klientit, periudhën dhe burimin.
- Në të njëjtën tabelë, KUSH ndryshohet me përzgjedhje personi dhe AFATI shkruhet
  manualisht (`DDMMYYYY` ose `DD.MM.YYYY`), me Ruaj/Anulo dhe validim date.
  API-ja merr datën ISO; bosh e heq afatin. PATCH ndryshon vetëm `assignee_user_id` ose `due_date`
  të shënimit të takimit. Këto fusha nuk transferohen te PX Notes dhe nuk
  ndryshojnë përgjegjësit apo afatet e taskave të lidhura.
- Klientët e takimeve ruhen te `meeting_clients`; një klient lidhet me shumë
  takime përmes `meetings.client_id`, vetëm për identifikim. `client_name` ruan
  emrin për payload-et ekzistuese. Emrat e njëjtë bashkohen sipas shkronjave të
  vogla dhe hapësirave; migrimi ruan/bashkon etiketat e mëparshme. Lista dhe
  krijimi janë te `/meeting-notes/clients`. Zgjidhen ose krijohen te Meeting
  Scheduler, detajet dhe lista Takimet; lista ka edhe filtër më vete sipas
  klientit. Lidhja ndryshohet përmes
  `/meeting-notes/meetings/{id}/client` nga çdo përdorues
  i kyçur (ADMIN/MANAGER/STAFF), njësoj si shënimet e takimit, përfshirë takimet
  e importuara pa krijues. Nuk krijon lidhje me projektin, historinë
  e projektit, taskat ose PX Notes; nuk dërgohet në Microsoft Calendar.
  `project_id` mbetet lidhje më vete, e përdorur nga historia ekzistuese dhe PX.
- Shkurtesat e klientëve paraqiten përmes `meeting-client-label.ts` te kolona dhe
  filtri i Takimeve, te kryerreshti i faqes së përbashkët të protokollit dhe te
  `MeetingClientPicker` (detajet dhe Meeting Scheduler).
  Emri i plotë shfaqet në hover; kërkimi në Takimet pranon emrin dhe shkurtesën.
  ID-ja dhe emri i ruajtur mbeten të njëjtë; klientët pa shkurtim të përcaktuar
  shfaqen me emrin e plotë. Kjo paraqitje nuk klasifikon takime PARA/PAS dhe nuk
  ndryshon historinë sipas projektit, raportet, PX Notes apo Microsoft Calendar.
- Kolonat Data / Ora, Pjesëmarrësit dhe Shënime të hapura te lista Takimet
  përdorin `starts_at`, `next_session`/`last_session`, `participant_ids` dhe
  `counts.open_notes` nga `/meeting-notes/overview`; inicialet/emrat lexohen nga
  `/users/lookup` përmes `useUsersMap`. Data e takimit njëherësh ruan datën lokale
  origjinale; përsëritjet shfaqin seancën e radhës me orën lokale të takimit.
  E radhës përdoret vetëm për përsëritjet. Numri i shënimeve të hapura përjashton
  shënimet e mbyllura dhe ato me detyra të krijuara (të cilat numërohen te Detyrat).
  Këto kolona nuk shtohen automatikisht te detajet, Historia e klientit,
  Regjistrimet ose raportet; API-ja dhe caktimet e pjesëmarrësve nuk ndryshojnë.
  Tabela Takimet renditet sipas datës dhe orës që shfaq. Sot dhe takimet e
  ardhshme dalin në rend rritës, takimet e kaluara në rend zbritës, dhe ato
  pa datë në fund.
- Lista Takimet përjashton plotësisht interne PARA/PAS (lidhjet
  `pre_external_meeting_id` / `paired_external_meeting_id`), edhe nga kërkimi,
  numërimet. Eksterne fizike me tonin `outlook-blue` mbeten të fshehura në listë;
  opsioni për t'i përfshirë është hequr. Krijimi dhe të dhënat e
  interne PARA/PAS nuk ndryshojnë. Klasifikimi përdor `meeting-notes-overview.ts` dhe
  ngjyrat ekzistuese nga `meeting-tone.ts`. API-ja `/meeting-notes/overview`
  përdoret edhe për lidhjen e regjistrimit me takim te Regjistrimet: mos e
  filtro globalisht, sepse do të hiqte takime nga ajo përzgjedhje. Detajet,
  seancat dhe historia e klientit mbeten të arritshme për takimet e fshehura.
- Te Regjistrimet → Ndrysho lidhjen me seancën, lista përdor formatin Data /
  Ora të Takimeve pranë titullit. Lidhja aktuale paraqitet veçmas dhe
  `recording_date` identifikon takimet e ditës së regjistrimit me statusin e
  seancës. Seancat e anuluara të kësaj dite çaktivizohen te sugjerimet.
  Lidhja aktuale duket edhe me formularin të mbyllur. Takimet e së njëjtës
  ditë shfaqen drejtpërdrejt, ndërsa datat e tjera hapen sipas kërkesës.
  Nëse përputhen edhe data dhe ora, lista
  shton fillimin e ID-së së takimit. Kontrollo zgjedhjen mes titujve identikë,
  si dhe ruajtjen e ID-së dhe datës së seancës së zgjedhur.
  Historiku i regjistrimeve lejon zgjedhjen e klientit, takimit, datës dhe
  faqes së shënimeve direkt në rresht kur hapet veprimi i lidhjes.
  Në pamjen normale shfaqen vlerat e ruajtura te Takimi / seanca dhe
  Klienti / faqja e shënimeve. Zgjedhësi i takimit nxjerr në krye datën e
  regjistrimit dhe kërkon edhe në datat e tjera, brenda filtrit të klientit.
  Faqja e përbashkët për një seancë eksterne zgjidhet nga faqet e atij
  klienti. API-ja e regjistrimeve kthen klientin dhe faqen e lidhur.
- Kolona Regjistrimi te Takimet kërkon `include_recordings=true` nga
  `/meeting-notes/overview` dhe lidh regjistrimet sipas `meeting_id`.
  Çdo lidhje tregon datën e seancës dhe orën e nisjes së regjistrimit.
  Për regjistrimet e vjetra pa datë seance përdoret data lokale e nisjes.
  Kontrollo zero, një dhe disa regjistrime,
  rilidhjen, përjashtimin e regjistrimeve të fshira dhe hapjen e lidhjes
  së saktë kur dy takime kanë të njëjtin titull.
  Veprimi “Lidh regjistrim” merr datën dhe orën e rreshtit, ngarkon si
  parazgjedhje regjistrimet pa takim të asaj dite
  dhe përdor të njëjtën API për datën e seancës dhe faqen e shënimeve.
  API-ja rendit `unlinked_only` sipas nisjes së regjistrimit, nga më i riu,
  para ndarjes në faqe. Dialogu grupon sipas datës lokale të nisjes dhe
  shfaq orën në format 24-orësh, titullin, llojin dhe autorin në çdo rresht.
  Kontrollo sugjerimin brenda 15 minutave, datat e tjera, rilidhjen me
  konfirmim dhe dy takime me titull identik e ID të ndryshme. Kontrollo
  edhe nisjen nga Regjistrimet, historikun dhe detajin e regjistrimit.
  Seancat e anuluara dhe datat e ardhshme bllokohen në UI dhe API.
  Kur API-ja refuzon lidhjen gjatë ngarkimit pas punës pa rrjet, skedari
  duhet të ruhet me të njëjtën ID dhe të shfaqet njoftimi për rilidhje.
  Kontrollo përditësimin e Takimeve, Regjistrimeve, detajit të seancës dhe
  Historisë së klientit, si dhe rastin kur dikush tjetër e lidh regjistrimin
  ndërsa përzgjedhësi është i hapur.
- Shtyrja, mbyllja, strike-et dhe ndryshimet e afateve mund të ndikojnë te
  Realization, bazat e planit, numërimet dhe raportet, përveç paraqitjes së taskut.
- Kopjet historike/snapshot-et nuk krahasohen si të dhëna live. SHTYPI Today
  ka kopje të ngrirë në 16:00, të premten në 15:50; ruaj historikun dhe dallimin para/pas cutoff-it.
- Faqja KRAHASIMI I 1H SHTYPIT përdor kopjen e detyrave të
  Tomorrow të ruajtur automatikisht në 16:30, sipas datës së planifikuar
  (e premtja ruan të hënën). Kontrollo ruajtjen e vetme edhe me disa procese,
  Regenerate dhe emailin e Tomorrow, gjendjen aktuale para ngrirjes (16:00, të premten 15:50) dhe krahasimin
  e arkivuar pas saj. Mos rindërto një kopje të humbur me të dhënat e reja.
  Deploy-i kontrollon orën lokale të raportit para migrimeve dhe para rinisjes
  së backend-it. Kontrolli fillestar para ndaljes së shërbimeve pret nga 15:45
  deri në 16:03 çdo ditë dhe nga 16:15 deri në 16:33 në ditët e punës.
  Kontrolli para migrimit ose rinisjes përdor 10 minuta para orarit dhe 3 minuta
  pas tij. Kontrollo të dyja kopjet kur deploy-i kalon pranë këtyre orareve.
  Kolona “Çfarë ndryshoi” liston fushat që kanë ndryshuar: llojin, slotin,
  AM/PM, përgjegjësin, Due date dhe Start date.
  Kolona e planit shfaq orën e kopjes së ruajtur. Te Plani dhe Sot shfaqen
  vetëm vlerat e fushave që kanë ndryshuar, nga një rresht për fushë.
  Përgjegjësit shfaqen te Kush.
  Detyrat DONE përjashtohen nga krahasimi dhe numërimi, edhe kur arkivat e
  vjetra i shënojnë si “Shtuar sot” ose kur mbyllja zhvendos datën a slotin.
  API-ja e krahasimit përjashton edhe ID-të e detyrave të fshira, përfshirë
  rreshtat në krahasimet e arkivuara. Kur filtri i mungesës gjithëditore
  heq detyrën nga Today, kolona Sot shfaq “Mungesë”. Për arkivat e vjetra,
  arsyeja nxirret nga përgjegjësit në plan dhe mungesat e regjistruara deri
  në çastin e ngrirjes, kur ato të dhëna janë ende të disponueshme.
  Kryet e tabelës mbetet i dukshëm gjatë scroll-it. Rreshtat ndjekin rendin
  e departamenteve dhe stafit nga Weekly Planner. Nr., Kush dhe Detyra
  përdorin ngjyrën e statusit të sotëm ose atë të ruajtur kur ky i pari mungon.
  Due date dhe Start date ruhen në snapshot-in e planit. Për zhvendosjet nga
  planet e vjetra, historiku i detyrës plotëson vlerat që mungojnë vetëm me
  ngjarje mes ruajtjes së planit dhe prerjes së krahasimit. Një zhvendosje
  pa ndryshim të verifikuar në Due date ose Start date nuk shfaqet në tabelë.
  Dallo fushën e panjohur nga një datë e hequr.
  Kontrollo që lidhja shfaqet vetëm te Today më vete, edhe pse Admin Tasks
  ndan komponentin. Lidhja hap faqen e krahasimit me datën e raportit dhe
  lidhja e kthimit ruan po atë datë. Hyrja nga menyja përdor datën e sotme.
  Për GA lidhja e menysë vendoset menjëherë para Takimet. Për përdoruesit e
  tjerë është te Reports & Control. Kontrollo që secili ta shohë vetëm një herë.
  M3 End of Day dhe 1H Reports për GA përdorin gjeneruesin
  e SHTYPI. Verifiko që krahasimi mbetet jashtë raporteve, emailit dhe eksporteve.
- Notes nga Mira kanë rregulla të veçanta dukshmërie në raporte. Mos supozo se
  çdo Note duhet të dalë në çdo raport; dallo regjistrimin nga tasku i krijuar.
- Regjistruesit Discord 1H dhe Mira Zhvillim ruajnë fillimisht tekstin e transkriptuar
  sipas folësit, pa kohë pranë replikave, pastaj një përmbledhje të shkurtër nga i njëjti takim.
  Kontrollo përmbajtjen te Mira → Shënimet, PX Notes dhe rezultati në Discord
  për ruajtje manuale. Pas dështimit përfundimtar të përmbledhjes, transkripti
  vazhdon të ruhet. Mira Host ka përmbledhje të veçantë te Mira → Takimet.
- “Mira, shëno … fund shënimi” nga një folës me llogari Discord të lidhur
  krijon një shënim më vete direkt te PX Notes. Edhe “fond, shënime” mbyll
  diktimin e shënimeve në PX Notes dhe PX JAV. Kontrollo komandat e ndara
  në segmente, folësit që ndërhyjnë dhe riprovimet. Në All Tasks/Notes burimi
  shfaqet me tekst të thjeshtë. Diktimet nuk shtohen në listën Mira → Shënimet
  ose në listat e shënimeve të raporteve që përjashtojnë shënimet e Mirës.
- Për të dy regjistruesit, “fund titulli” ndan titullin me shkronja të mëdha
  nga teksti në rreshtin pasues. Pranohen edhe “fund titullit”, “fund titull”,
  “fund titulle”, “fund titullë” dhe format e bashkuara si “fundtitulli”.
  Për PX Notes, PX JAV dhe detyrat pranohen edhe format me “nd”, si
  “nd titullin”, “nd titulli”, “nd titullë” dhe “ndtitulli”.
  Kur ndarësi mungon ose nuk njihet,
  “fund shënimi” ruan gjithë tekstin e diktuar. Kontrollo rreshtat në PX Notes,
  Excel dhe shënimin e lidhur te Mira → Takimet.
- “Mira, planifiko … fund shënimi” krijon shënim direkt në PX JAV për të dy
  regjistruesit. Pranohen edhe “planfiko” dhe “planifko”, me ose pa `ë` ose
  `e` në fund, njësoj si “planifiko”.
  Për PX JAV, “fond titulle” pranohet gjithashtu si ndarës. “Planifiko.” në fillim të segmentit
  mund të njihet pa “Mira” kur i njëjti segment përmban mbylljen e plotë.
  Përdor të njëjtat variante të “fund titulli” dhe ruan gjithë
  tekstin pa ndarës të njohur. Shënimi hyn në PX JAV dhe PX JAV Kontrolli
  me rregullat ekzistuese të një shënimi të hapur pa detyrë të krijuar.
- Të dy regjistruesit pranojnë edhe variantet e transkriptuara “Mira shëna”,
  “Mirëa shëno”, “Mirashënë”, “fund shënime”, “Mira detyr” dhe “fund detyra”.
  Në diktimin e detyrave, `EFA` përputhet
  edhe me profilin “Elsa Ferati”. Nëse përputhen dy profile aktive, detyra
  nuk krijohet.
- Diktimi i një detyre nga 1H ose Mira Zhvillim ruan në të njëjtin transaksion
  detyrën 1H dhe shënimin e lidhur në PX Notes. Pas inicialeve, “fund titulli”
  dhe variantet e tij, përfshirë “font titulle”, e ruajnë pjesën e parë me
  shkronja të mëdha si titull të detyrës. Vazhdimi ruhet në rreshtin pasues
  të shënimit të lidhur. Pa ndarës
  të njohur, i gjithë diktimi pas inicialeve përdoret si titull, si më parë.
  “Fond detyrës” e mbyll detyrën edhe kur shprehja ndahet në dy segmente.
  Kontrollo diktimin e një shënimi PX Notes dhe një planifikimi PX JAV menjëherë pas saj.
  Kontrollo që “Task Created”
  të hapë detyrën ekzistuese dhe që burimi të shfaqet te Task Details,
  Common View, My View, Development, Graphic Design, Product Content,
  Finance dhe eksportet përkatëse. Raportet që përjashtojnë shënimet e
  Mirës vazhdojnë ta përjashtojnë shënimin e lidhur.
- Kur diktimi i Mirës ka detyrë të lidhur, qeliza SHËNIMI në PX Notes merr
  ngjyrën sipas statusit të detyrës. Printimi kopjon ngjyrën nga tabela.
  Excel-i përdor hartën e vet të ngjyrave të statusit.
- Mira Host lexon Done/strike përmes filtrimit dhe snapshot-it të përbashkët me
  1H Reports; ndryshimet te këta ndihmës kontrollohen edhe te raportet/SHTYPI.
  Radha e raportimit ka përjashtime sipas slotit: LH, EH, EF dhe RA nuk marrin
  radhë në 11:50 dhe 16:00, përfshirë rishikimin PM në 11:50. Kontrollo ftesat,
  praninë, radhët e ruajtura/rinisjen dhe listën te Mira → Takimet; personat e
  përjashtuar nuk duhen shpallur mungesë. Ky rregull nuk filtron detyrat në
  Common View, SHTYPI ose 1H Reports dhe nuk ndryshon slotet e tjera.
  `turns_view` përdoret edhe nga përmbledhjet/Mira Notes dhe dërgimi në PX Notes;
  atje ruhen faktet dhe shënimet historike me `include_slot_excluded=True`,
  pa i rifutur personat në radhën ose statuset e raportimit.
  Hyrja zanore është Notes të reja → Done → Strikes; për kategori bosh lexohet
  shkurt se nuk ka të reja. Edhe këto fjali kërkojnë konfirmim audio, pa krijuar
  përmendje për detyra ose Notes që mungojnë. Ky rend i audios nuk ndryshon
  gjeneruesit e raporteve. Afati pyetet vetëm kur mungon; PËRGJIGJA e shkurtër
  ruhet siç u tha, pa diktuar zotime ose data. Pas konfirmimit të pjesës së fundit,
  kontrolluesi mund të kalojë në pritje të heshtur me `wait_for_staff` para orës
  zyrtare, pa një përgjigje tjetër të modelit. Kontrollo që audioja, reagimet
  automatike dhe rikuperimi i përgjigjes të mos e thyejnë këtë pritje, ndërsa
  konfigurimi i stafit/mbylljes dhe rezultatet e vonuara ruajnë fazën e saktë.
  `mira_host_speech` përgatit vetëm shqiptimin e Host (titujt, hyrjen dhe kodet):
  shkurtesat teknike dhe përqindjet lexohen shqip; adresat, skedarët dhe versionet
  ruhen si identifikues. Verifiko që titujt, argumentet e shkrimit dhe përmendjet
  e ruajtura mbeten burimi origjinal dhe që konfirmimi i audios përputhet me
  tekstin e përgatitur. Pyetjet e stafit/PM nuk duhet të rilexojnë lista ose
  etiketa teknike dhe kufiri i kohës nuk duhet të përdoret si minimum raportimi.
  Pas përgjigjes mjafton “Në rregull”/“Dakord” dhe direkt pyetja tjetër, pa
  njoftime kujtese ose ruajtjeje. Kontrollo udhëzimin bazë dhe rikuperimin zanor
  të worker-it, si në test ashtu edhe në takim real.
  Në 16:00 secili pyetet në fund për vazhdimin nesër sipas planit, edhe kur ka
  detyra të hapura/BLL; në rishikimin PM të 11:50 pyetet nëse vazhdon në PM
  sipas planit. Një “po” mjafton; për “jo” sqarohet vetëm ndryshimi. Mos pyet
  sërish kur personi e ka sqaruar tashmë. PM ruhet te `record_pm_review`, nesër
  te shënimi i shkurtër `summary` i radhës; kontrollo transkriptin, Mira → Takimet
  dhe shënimet e përmbledhura/dërguara në PX Notes pa ndryshuar planifikimin.
  Rikuperimi i përgjigjes duhet të ruajë udhëzimin e fazës aktive; nuk duhet
  të humbasë pyetjen e slotit ose të rrëfejë “po e mbaj shkurt/po vazhdoj”.
  “Po/jo” nga folësi aktual pas pyetjes kërkon vazhdim edhe nëse modeli e
  injoroi; reagimet gjatë audios së Mirës vazhdojnë të filtrohen.
  Përmendja e një PX Note nga Host nuk e bën atë Note të krijuar nga Mira.
  Përjashtimet e detyrave nga leximi i Host nuk duhet të ndryshojnë raportet e
  përgjithshme. Hyrja para takimit dhe fillimi zyrtar i stafit/pranisë janë hapa
  të veçantë; kontrollo edhe nisjen manuale dhe rishikimin PM në 11:50.
  Në 16:00 radha dhe njoftimi paraprak i Host përfshijnë edhe përgjegjësit që
  kanë vetëm BLL. Pas rilidhjes kontrollo rikthimin e radhëve të papërfunduara
  dhe ruajtjen e raportimeve/fakteve të mëparshme, përfshirë rishikimin PM.
- Në 11:50 radha e Host përfshin edhe përgjegjësit që kanë vetëm detyra të
  pambyllura nga slotet e mëparshme, pas personave të slotit aktual. Kontrollo
  edhe ftesën paraprake dhe shmangien e dublimeve/mungesave. Nisja PM duhet të
  kontrollojë burimin e freskët dhe radhën e ruajtur edhe kur snapshot-i i stafit
  nuk ka detyra PM. Mbyllja dhe skedarët e rikuperimit të Host mbajnë tentativën
  e lidhjes (`join_attempt`); një kërkesë e vjetër nuk duhet të mbyllë rinisjen.
  Pas upload-it të rikuperimit, fshi vetëm snapshot-in e rikuperuar: rinisja
  mund të ketë ruajtur një transkript më të ri në të njëjtin skedar ndërkohë.
  Skedarët e rinj ruhen veçmas për çdo tentativë; lexo edhe formatin e vjetër
  `<meeting_id>.json`. Rinisja dhe pastrimi i tentativës së vjetër nuk duhet të
  mbishkruajnë/fshijnë rreshtat, metrikat apo konfirmimet ende të padërguara.
  Anulimi i procesit regjistrohet si ndërprerje, jo si takim i përfunduar;
  ruaj identitetin e tentativës edhe kur ndalimi ndodh para lidhjes zanore.
  Nisja e dështuar gjatë përgatitjes së kredencialeve mbyll vetëm tentativën
  përkatëse; kontrollo përsëri gjendjen para kthimit të një sesioni të gatshëm.
  Në ndalim prit me kufi shkrimet që janë në punë para upload-it përfundimtar.
  Rikuperimi ka kufij kohe për kërkesat dhe kalon me radhë te skedarët e tjerë,
  që një skedar i dëmtuar ose kërkesë e bllokuar të mos pengojë takimet pasuese.
  Përmbledhjet dhe shënimet për person krijohen në sfond dhe shfaqen te Mira / PX
  Notes: kontrollo veçmas nëse një rezultat i vonuar i gjenerimit mbishkruan një
  transkript më të ri ose përmbledhjen pas rinisjes. Kjo varësi kërkon kontroll
  edhe kur takimi vetë është rikuperuar me sukses.
- Kur një kategori ka fushë gri në Excel, kjo pasqyron kontrollin e dakorduar
  për atë kategori. Nuk provon mungesën e çdo varësie të ardhshme: për një fushë
  ose sjellje të re, ndiq implementimin dhe rishiko hartën.
- Kontrollo rolet ADMIN/MANAGER/STAFF, filtrat e departamentit/personit/datës,
  cache-in dhe rifreskimin kur ato ndikojnë në sjelljen që po ndryshon.

## Kontrolli i deployment-it të frontend-it

`frontend/scripts/deploy-release.ps1` përgatit dy versione me varësi të veçanta
nën `PM2_HOME/primeflow-deploy/frontend-releases`. Kontrollo kandidatin në
`127.0.0.1:3301` para ndërrimit dhe commit-in që shërbehet në portën 3000 pas tij.
Ruaj versionin aktiv gjatë instalimit dhe build-it, si dhe versionin e mëparshëm
për rikthim nëse nisja në portën 3000 dështon.

Për aktivizimin e parë, instalo gateway-n me `deploy/install-gateway.ps1`
dhe Caddy për Windows në serverin ku punon lidhësi i Cloudflare Tunnel.
Ruaj adresat aktuale të origjinës në Cloudflare për rikthim. Nëse tuneli
ka lidhës në serverë të ndryshëm, verifiko arritshmërinë nga secili përpara
ndryshimit. Për lidhësin në serverin e PrimeFlow përdoren këto destinacione.

| Hostname | Shërbimi i tunelit | Prova publike para push-it |
| --- | --- | --- |
| `primeflow.primexeu.com` | `http://127.0.0.1:13000` | `GET /login` kthen 200 dhe header-in `X-PrimeFlow-Origin: 3000` |
| `api-flow.primexeu.com` | `http://127.0.0.1:18080` | `GET /health` kthen `status=ok` dhe `X-PrimeFlow-Origin: 8080` |

Gjatë deploy-it gateway lexon dy skedarë lokalë për të zgjedhur destinacionin
e çdo kërkese të re. Proceset në portat 3301 dhe 8000 marrin përkohësisht
trafikun përkatës pasi kalojnë kontrollin. Lidhjet e hapura përfundojnë te
procesi i vjetër. Pas verifikimit publik, lidhja e njoftimeve rilidhet te
origjina e zgjedhur. Kontrollo rikuperimin e njoftimeve të humbura gjatë
kalimit, numëruesin në shiritin e sipërm dhe komentet me shenjues.
Nëse një lidhje tjetër ose kërkesë e gjatë e mban procesin të zënë
për 20 minuta, workflow dështon para ndaljes së tij dhe lë trafikun në
destinacionin e verifikuar. Nëse deploy ndërpritet, kontrollo të dyja
origjinat dhe header-in publik përpara rinisjes. Testi në Windows përdor
`python deploy/test_gateway.py <caddy.exe>` me portat lokale të lira.

Përditësimet e DB-së dhe API-së duhet të funksionojnë edhe me versionin
që shërben gjatë kalimit. Ndaje heqjen e kolonave ose ndryshimin e kontratës
nga deploy-i që zhvendos lexuesit. Kontrollo hyrjen, një faqe të hapur që
ngarkon një chunk të vjetër dhe një kërkesë API në vazhdim. Para rinisjes
së botëve, `backend/scripts/wait_for_mira_deploy.py` pret mbylljen e seancave
1H, Mira Zhvillim dhe Mira Javor Short, përfundimin e shënimeve dhe mbylljen
e takimit Mira Host. Mira Zhvillim dhe Mira Javor Short ruajnë rezultatet e
kontrollit të panelit dhe kanalit zanor kur ripublikojnë statusin periodik.
Shkëputja i pastron rezultatet për të kërkuar verifikim pas rilidhjes.
Verifikimi i publikimit riprovon brenda afatit kur Windows bllokon
përkohësisht leximin e skedarit të statusit të një boti.

`.github/workflows/deploy.yml` përdor `frontend/scripts/wait-for-readiness.ps1`
për kandidatin, rikthimin e versionit të mëparshëm dhe kontrollin përfundimtar.
Ndryshimet e këtij kontrolli ndikojnë pranimin ose rollback-un e gjithë build-it,
përfshirë Common View, Department Views, Finance dhe faqet e raporteve; nuk
ndryshojnë renderuesit ose të dhënat e tyre. Kontrollo përgjigjen e vonuar,
gabimet HTTP dhe refuzimin e një faqeje HTTP 200 me commit të vjetër. Vetëm pas
kontrollit të commit-it të ri përditësohet shënuesi `frontend.sha`. Prova lokale
e kontrollit nuk zëvendëson verifikimin e deployment-it real në server.

## Vazhdimësia e asistentit të GA-së gjatë deploy-it

Connector-i MCP i Claude dhe boti i përmendjeve në Discord përdorin API-në
përmes gateway-t lokal në portën 18080. Ndërrimi midis porteve 8000 dhe 8080
shërben thirrjet e Claude për detyrat, PX Notes, tabelën javore të GA-së,
raportet 1H dhe M1/M2/M3, si dhe listën e Discord-it. Knowledge PX përdor
connector-in e vet në portën 8772.

`deploy/deploy-ga-assistant.ps1` rinis secilin proces vetëm kur ndryshojnë
skedarët ose konfigurimi përkatës, ose kur procesi duhet rikuperuar. Aktivizimi
i parë vendos gateway-n për të dy proceset. Një ndryshim i vetë connector-it
mund të ndërpresë një thirrje MCP në vazhdim gjatë rinisjes.

Deploy-i verifikon endpoint-in e brendshëm të OAuth dhe kontekstin e botit
përmes gateway-t, si dhe përgjigjen OAuth të connector-it lokal dhe publik.
Për provën në prodhim, krahaso PID-et e dy proceseve gjatë një deploy-i vetëm
të API-së dhe provo leximin nga Claude para, gjatë dhe pas ndërrimit të
origjinës. Përmendjet e reja provoji me një mesazh në kanalin e konfiguruar.

## Pikat kryesore në kod

- GA PERSONAL (GAP) është hapësirë personale. Për listat dhe raportet e punës
  përdor `Department.work_select()`. Vetëm administratori te Users kërkon
  `/departments?include_household=true` për të menaxhuar anëtarësinë.
  Kontrollo që GA të mbetet i veçantë nga GAP. Verifiko Development, Graphic
  Design, Product Content, My View, Finance, Common View, planifikuesit, 1H,
  M1/M2/M3, Realization ditore/javore/mujore, eksportet dhe proceset automatike.
  Te M3 PIKAT kontrollo totalin, numrin e punonjësve, mungesën e të dhënave
  dhe raportet e ruajtura, përfshirë M3 Control dhe përgjigjet në Discord.

- Llogaria teknike `primeflow-mcp` mbetet aktive në Administration → Users.
  `User.work_staff_filter()` e përjashton nga listat e stafit, Common View,
  planifikimi, 1H SHTYPI Sot/Nesër (edhe personat pa slot), M1/M2/M3 dhe eksportet.
  Listat që përfshijnë edhe GA PERSONAL përdorin `User.non_service_filter()`.
  Kontrollo edhe Skills, Question Library, File Access, tiketat, Mira, analizën
  e regjistrimeve dhe pjesëmarrësit nga Outlook. Verifiko raportet e rigjeneruara.

- NLL dhe AM/PM redaktohen nga rreshti i detyrës te Daily Report në My View
  për Development, Graphic Design, Product Content dhe Finance. Rreshtat
  sistemorë shfaqin frekuencën dhe periudhën si tekst. Statusi i detyrës
  sistemore redaktohet nga kontrolli i statusit. Ruajtja kalon nga
  `PATCH /tasks/{id}`, përfshirë arsyetimin ekzistues për lloje të ndryshme
  në detyrat e përbashkëta. Kontrollo filtrin AM/PM, renditjen, slotin 1H,
  printimin dhe NLL/AM/PM në Excel-in ditor dhe në raportin Excel të Finance.
  Për të dhënat e ruajtura kontrollo Common View, Weekly Planner, 1H SHTYPI
  Sot/Nesër, 1H Reports, M1, M2, M3 dhe krahasimin e planit ditor.
- Department → filtri i personit hap Daily Report të personit në Development,
  Graphic Design, Product Content dhe Finance. Stafi redakton të dhënat ditore
  të kolegut në departamentin e vet. Kontrollo ndërrimin e personit, raportin
  e zgjedhur në print/Excel, komentet RLZ, simbolin, slotin dhe PO/JO për PM.
  Autori i ndryshimit dhe personi të cilit i përket përgjigjja ruhen veç.
- Filtri i personit në këto katër pamje përdor listën aktive nga API-ja.
  Development, Graphic Design dhe Product Content e marrin listën veç nga
  kopja e ruajtur e faqes. Finance e rifreskon nga `/users`. Kontrollo
  çaktivizimin pa ia hequr departamentin, një faqe të lënë hapur dhe kthimin
  te lista e përbashkët kur personi i zgjedhur hiqet nga filtri.
  M2 PIKAT dhe Discord marrin përgjigjen e personit të zgjedhur.

- My View dhe Daily Report i personit të zgjedhur në Department ngarkojnë
  raportin me slotet 1H paralelisht me kopjen lokale, me çelës sipas llogarisë,
  departamentit, personit dhe datës. Kontrollo hyrjen e parë, rikthimin dhe
  ndërrimin e datës ose personit ndërsa përgjigjja është ende në pritje.
  `/reports/daily` i filtron detyrat e zakonshme sipas datës para se të lexojë
  slotet dhe të dhënat shoqëruese. Kjo vlen edhe për Daily Report në Admin Tasks.

- Kartat e detyrave te 1H SHTYPI Sot/Nesër shfaqin rreshtin e parë të
  titullit dhe ruajnë kryqëzimin brenda tij. Kontrollo pamjen nga snapshot-et,
  printimin e 1H SHTYPI nga Common View, gjeneruesin në Admin Tasks, emailin
  dhe eksportet Excel/PNG/DOCX. Tabela e integruar te 1H Reports dhe tabela e
  simboleve të nesërme te M3 përdorin formatin e njëjtë. Snapshot-et e
  mëparshme përshtaten në leximin e HTML-së së ruajtur.

- Kur një detyrë hapet nga lista PX Notes, editori lexon shënimin burimor
  nga `GET /ga-notes/{id}` dhe përdor versionin nga hapja gjatë ruajtjes me
  `task-bundle`. Kontrollo ruajtjen menjëherë pas Create Task, pa rifreskuar
  faqen, dhe refuzimin kur shënimi ndryshon pasi editori është hapur.
  `POST /tasks/by-ga-notes/summary` ngarkon detyrat e lidhura para hapjes së
  editorit. Kontrolloje me shënime që kanë së paku një detyrë të lidhur në PX
  Notes, PX JAV, Weekly Planner Short, Task Details dhe editorin e shënimit
  burimor nga Daily Report në Department / My View.

- Editimi i titullit dhe strike nga **Department / My View** (Development,
  Graphic Design, Product Content, Finance) dhe Task Details përdor formatin e
  PX Notes. Pas Save në Daily Report, kontrollo që një rresht i shtuar në
  titull të shfaqet pa ringarkuar faqen. Në Finance kontrollo My View, raportin
  e personit të zgjedhur në Department dhe Excel-in që lexon rreshtat e tabelës.
  Për detyrat me burim PX JAV ose PX Notes, dialogu hap shënimin
  origjinal dhe ruan me `/plan-notes/{id}/task-bundle` ose
  `/ga-notes/{id}/task-bundle`. Për detyrat e tjera të përbashkëta, `PATCH /tasks/{id}`
  ruan titullin te kopjet aktive të grupit dhe regjistron strike për secilën.
  PX Notes dhe dialogu i përbashkët (edhe nga Simbolet dhe komentet) shfaqin
  komentet aktive dhe historikun e detyrave të lidhura si rreshta COM menjëherë pas titullit.
  Rreshtat shfaqen në fushën e tekstit dhe në Preview, pa hyrë në tekstin e
  shënimit gjatë ruajtjes ose në draftin e diktimit. Kontrollo pozicionin e
  kursorit, formatimin, strike, disa përgjegjës dhe komentet e diskutuara.
  Kontrollo tekstin, heqjen e strike, dy përgjegjës të së njëjtës detyrë,
  Common View, 1H Reports, 1H SHTYPI Sot/Nesër, tabelat M1/M2/M3 dhe eksportet
  Excel. Raportet e gjeneruara marrin ndryshimin gjatë rifreskimit ose
  rigjenerimit. Skedarët dhe snapshot-et e ruajtura përdorin gjendjen e
  datës së tyre.

- Kur `PATCH /tasks/{id}` ruan një strike të ri në titull ose përshkrim,
  detyra e redaktuar kalon nga To Do në In Progress. Përditësohen statusi
  ditor i Weekly Planner dhe historiku që përdorin Realization dhe 1H Reports.
  Për kopjet me status për person, kontrollo veçmas detyrën e redaktuar.
  PATCH i PX Notes dhe PX JAV, editorët `task-bundle` dhe sinkronizimi nga
  Regjistrimet e zbatojnë kalimin për kopjet aktive To Do që marrin të njëjtin
  strike. Weekly Planner Short dhe komandat e Discord/Mira përdorin të njëjtat
  rrugë. Shënimet pa detyrë nuk krijojnë detyrë nga strike.
  Provo Strike, Undo, ruajtjen e përsëritur, statusin e zgjedhur në formular
  dhe detyrën me pushim aktiv. Kontrollo klasifikimin e statusit në
  Common View, Daily Report dhe M1/M2/M3 pas rifreskimit.

- Në My View, qeliza TITULLI në Daily Report (Development, Graphic Design
  dhe Product Content) dhe në tabelën e Finance hap tekstin e plotë me klikim
  ose me butonin plus. `DailyTaskTitleCell` përdor përzgjedhjen e tekstit për
  Strike / Undo ose Ctrl+X dhe ruan te burimi i përbashkët. Në My View, në
  raportin e filtruar sipas personit dhe në Finance, Ctrl+X i dytë heq
  vijëzimin pa përzgjedhur sërish tekstin kur fokusi mbetet te i njëjti titull.
  Përzgjedhja e titullit me maus i jep fokus tekstit dhe ruan përzgjedhjen.
  Për Task API dërgon
  `expected_title`. Për PX Notes/PX JAV dërgon `expected_updated_at` në
  `task-bundle`. Kontrollo të njëjtën pjesë te dy përgjegjës, heqjen e
  vijëzimit dhe përplasjen e dy ndryshimeve.
  `GET /reports/daily` duhet të ruajë `ga_note_origin_id` dhe
  `plan_note_origin_id` në detyrat e raportit, që qeliza të ruajë vijëzimin
  te shënimi burimor edhe kur raporti zëvendëson të dhënat nga lista e detyrave.

- Lapsi lart në qelizën TITULLI të Daily Report në My View dhe në raportin e
  filtruar sipas personit në Development, Graphic Design dhe Product Content
  hap `SourceNoteTaskEditDialog` për rreshtat e redaktueshëm me ID detyre.
  Në raportin e filtruar të një kolegu, redaktuesi i detyrës përdor lejet e
  API-së së detyrave edhe kur autori punon në departament tjetër. Finance e
  hap redaktuesin nga kolona Actions. Kontrollet e raportimit për personin
  vazhdojnë të përdorin lejet e tyre.
  Listat e detyrave poshtë Daily Report përdorin gjithashtu lejen e Task API
  për hapjen dhe ruajtjen e redaktuesit, përfshirë kur lista shfaq të gjithë.
  Rreshtat SYS e fshehin lapsin në këto pamje. Finance fsheh butonin Edit në
  kolonën Actions për rreshtat SYS. Për detyrat
  nga PX Notes ose PX JAV, dialogu hap shënimin burimor dhe ruan fushat e
  përgjegjësve përmes `task-bundle`. Për detyrat e tjera hap `TaskEditDialog`.
  Pas ruajtjes rifreskohen detyrat dhe Daily Report. Kontrollo një detyrë me
  dy përgjegjës, një detyrë pa shënim dhe printimin pa butonin e ekranit.

- Kur ndryshon titulli në Create Task të PX JAV, `POST /tasks` ruan tekstin
  burimor dhe krijon kopjet në të njëjtin transaksion, si te PX Notes.
  Provo ndryshimin vetëm të kryerreshtit, formatimin e pikave, konfliktin
  me një redaktim të mëvonshëm të shënimit dhe krijimin për dy përgjegjës.
  Kontrollo titullin në PX JAV, në My View dhe në planifikuesin Short.

- Para ruajtjes së slotit 1H 16:00, API-ja kontrollon nëse përgjegjësi ka një detyrë
  aktive dhe të hapur Bllok PM në të njëjtën datë. Për slotin individual të një
  detyre të përbashkët kontrollohet vetëm përgjegjësi që po ndryshon slotin e vet.
  Rikujtimi del në My View dhe në pamjet Development, Graphic Design, Product
  Content dhe Finance, në Task Details përmes dialogut të përbashkët, në PX
  Notes/PX JAV dhe në formularin nga regjistrimet. Në Discord shfaqet në kartat
  M3 dhe në asistent. “Vazhdo me 16:00” ruan slotin. “Ndërro slotin” hap
  oraret e tjera të disponueshme dhe ruan atë që zgjidhet. Common
  View, 1H SHTYPI Sot/Nesër, 1H Reports dhe raportet M1/M2/M3 përdorin të
  dhënat e ruajtura nga rrjedhat ekzistuese.

- Dialogu Edit Task te All në Development, Graphic Design dhe Product Content
  ruan slotin 1H/R1 me Update, edhe për kopjet nga PX Notes dhe PX JAV. Si
  editori i përbashkët i Finance, përdor datën efektive të planifikimit nga API-ja
  e detyrës. Zgjedhësi në tabelën Daily Report vazhdon të përdorë datën e raportit.
  Kontrollo caktimin, heqjen dhe anulimin në My View dhe në pamjen e departamentit,
  si edhe pasqyrimin te Common View, 1H SHTYPI Sot/Nesër, 1H Reports dhe M1/M2/M3.

- Daily Report i Development, Graphic Design, Product Content dhe Finance
  shfaq slotin e detyrës 1H/R1 nga PX Notes kur data e raportit s'ka slot
  të caktuar. Caktimi personal dhe sloti i datës kanë përparësi. Kontrollo
  edhe printimin e Daily Report në pamjet ku shfaqet kolona e slotit.

- Knowledge PX → Prompts hap formularin Create Task të PX Notes përmes
  `taskFor`. Titulli i marrë nga shënimi kalon në tekst të thjeshtë para
  numërimit të karaktereve dhe ruajtjes përmes `POST /tasks`. PX JAV ka
  formularin e vet Create Task dhe duhet kontrolluar veçmas.

- ASIST GA – DET GA lidh M1 Start of Day, After Break, Meetings Report,
  M1/M2/M3 PIKAT dhe 1H SHTYPI Sot/Nesër me `?date=YYYY-MM-DD`.
  Për datat e arkivuara SHTYPI përdor snapshot-in e datës, edhe te Nesër.
  Mjetet MCP për riorganizimin lexojnë dhe ruajnë fushat e M1 PIKAT sipas
  datës. Vendimi i mëparshëm PO/JO ruhet veç nga shenja e diskutimit BZ M1.
  Kontrollo edhe preview, email dhe eksportet e M1 PIKAT. Lista
  PX e afateve përdor përgjegjësin ose konfirmuesin GA si lista GA Tasks.
  Agjenda MCP lexon simbolet e ruajtura që përdorin Common View, 1H
  dhe raportet M1/M2/M3. Takimet lexojnë të njëjtën ditë dhe status si GA
  Time Table dhe shënimet e Takimeve. Shënimi «reacted» te GA Devices është
  gjendje e listës MCP. Përfundimi i detyrës kalon nga shërbimi ekzistues
  dhe pasqyrohet në Task Details, Common View, My View, Development,
  Graphic Design, Product Content, Finance dhe në raportet e lidhura.

- Tema Light / Dark / System: `frontend/src/lib/theme.ts` vendos klasën `dark`
  para renderimit dhe ruan `primex-theme` në localStorage; System ndjek ndryshimet
  e pajisjes dhe zgjedhja sinkronizohet mes skedave. `theme-switcher.tsx` në
  Topbar dhe njoftimet Sonner përdorin `use-theme.ts`. Variablat në `globals.css`
  dhe ngjyrat e vjetra në `theme-utilities.css` ndikojnë gjithë aplikacionin:
  Common View, My View, Development, Graphic Design, Product Content, Finance,
  planifikuesit, PX Notes/PX JAV dhe faqet M1/M2/M3. Kontrollo secilën pamje
  veçmas për ngjyra inline/arbitrare. Rregullat e temës vlejnë vetëm në ekran;
  printimi ruan variablat Light. Preview-t në iframe (1H Reports, SHTYPI dhe
  raportet që përdorin HTML të gjeneruar), email-et dhe eksportet kanë stile
  të veçanta dhe nuk trashëgojnë temën e faqes prind.

- Në Daily Report të Development, Graphic Design, Product Content dhe Finance,
  dy simbolet kalojnë në rresht tjetër kur qeliza është e ngushtë. Kontrollo që
  ikona e komentit të mbetet brenda kolonës SIMBOLI, edhe në My View.
  Listat Project Tasks, Fast Tasks dhe WFC INT në Development, Graphic Design
  dhe Product Content përdorin të njëjtën paraqitje kompakte në My View dhe
  Department. Në Project Tasks kontrollo që dy simbolet dhe ikona e komentit
  të mos hyjnë në kolonën STATUS edhe kur tabela ka gjerësi fikse.
  Printimi, Excel-i dhe raportet 1H, M1, M2 dhe M3 kanë paraqitje të veçanta.
- Vendosja direkte e simboleve: Weekly Planner (kartat e projekteve, sistemore,
  të shpejta dhe kutia e planifikimit), Common View javore, Monthly Planner,
  Open Tasks, Admin Tasks, WFC INT, Projects, Task Details, PX JAV dhe preview i 1H Reports përdorin
  redaktuesin e përbashkët. Common View javore paraqet një kontroll për kartën
  me disa persona. Dialogu nis me “Për të gjithë” dhe ruan të njëjtat simbole
  në taskat e kartës, duke ruajtur komentet individuale. “Sipas personit” hap
  kontrollet e veçanta vetëm brenda dialogut. Kartat mbeten të bashkuara edhe
  kur simbolet ndryshojnë dhe kontrolli shfaq `⋯ ▾` me ngjyrë neutrale; hover-i
  tregon personat dhe simbolet e tyre. Kontrollet React dhe përzgjedhësi në
  preview SHTYPI Today/Tomorrow shfaqin dy simbolet si etiketa të ndara pa `+`.
  Përzgjedhësi i simboleve të SHTYPI hapet pranë butonit në dritaren e faqes
  dhe qëndron brenda pjesës së dukshme të saj. Kontrollo Today, Tomorrow dhe
  të dyja pamjet e integruara te Admin Tasks kur raporti është i rrëshqitur.
  Në SHTYPI dhe te redaktuesi i përbashkët, GA ruan simbolet drejtpërdrejt.
  Komenti ekzistues ruhet dhe mund të redaktohet nga butoni i komentit.
  Për GA, API-ja ruan zgjedhjen e simbolit edhe kur ndryshon nga zgjedhja e
  një kolegu. Dialogu i arsyetimit vazhdon të zbatohet për stafin. Kontrollo
  që ndryshimet e slotit dhe llojit të detyrës përdorin rregullat ekzistuese,
  ndërsa dallimi i simbolit mbetet i regjistruar për Discord Task Deliveries.
  Teksti i printimit/raporteve ruan formatin e vet. Inicialet mbeten
  në kartë. Deduplikimi i raporteve të printimit mbetet sipas simboleve;
  printimi nga shfletuesi shfaq vlerat individuale pa kontrollet.
  Lista PX Notes shfaq vetëm etiketa të simboleve ekzistuese, pa kontrolle
  direkte dhe pa tregues bosh. Kjo vlen edhe për Notes me burim PX JAV brenda
  kësaj liste; simbolet ndryshohen në Edit Note. Faqja më vete PX JAV dhe
  Weekly Planner ruajnë kontrollet e tyre. Editori i përbashkët i komenteve
  përdor të njëjtin Edit Note dhe nuk merr kontrolle të reja.
  `task-marker-updates.ts` përditëson vetëm kopjet live të të njëjtit task dhe
  pastron cache-in Common View. Printimi përdor vlerën e ruajtur, pa butonat.
  M1/M2/M3 kanë panelin “Simbolet e detyrave” për detyrat aktuale të datës;
  teksti i raportit përditësohet me rifreskim/rigjenerim, jo nga përputhja e
  titujve. Historiku/snapshot-et mbeten të pandryshuara. My View dhe Department
  Views në Development, Graphic Design, Product Content, Finance dhe SHTYPI
  Today/Tomorrow kishin tashmë vendosjen direkte. Simboli i Note-s dhe simbolet
  e detyrave të personave ruhen veçmas; mos i përhap automatikisht te të tjerët.
  Task Details mban ndryshimet e simboleve veç draftit të formularit, që ruajtja
  e një simboli të mos fshijë redaktimet e paruajtura të titullit/përshkrimit.
  Redaktuesi sinkronizon props-at e ndryshuara para renderimit; një renderim
  me të njëjtat vlera të ruajtura nuk duhet të anulojë ndryshimin optimist.
  Ky kontroll vlen edhe për përdoruesit ekzistues të komponentit në My View,
  Department Views, Finance dhe SHTYPI Today/Tomorrow.

- Tri etiketat e së premtes M1 – 3, 4 dhe 5 shfaqen me shkronja të mëdha në
  Common View dhe printimin e saj, në 1H Reports dhe në 1H SHTYPI Today/Tomorrow.
  Kontrollo preview, email dhe eksportet e raporteve të reja, përfshirë Excel-in
  e SHTYPI. Shkarkimet historike të 1H Reports ruajnë tekstin dhe numrat e snapshot-it.

- 1H Reports: prefikset M1/M2/M3 të pyetjeve shtesë përdoren nga i njëjti
  gjenerues në preview, email dhe eksporte Word, PNG e Text. Common View
  dhe 1H SHTYPI Sot/Nesër i përcaktojnë këto prefikse veçmas.
  Të premten, pikat 1–3 mbarojnë me (10:00) dhe pikat 4–5 me (14:20)
  në të tria pamjet dhe daljet përkatëse.
  Vetëm 1H Reports i filtron sipas slotit të zgjedhur. Pikat 1–3 dalin
  në 10:00 dhe pikat 4–5 në 14:20, me numrat origjinalë.
  Të enjten, tri pikat shfaqen me shkronja të mëdha dhe me orët 10:00,
  11:00 dhe 14:20. 1H Reports shfaq vetëm pikën e slotit të zgjedhur.
  Common View dhe 1H SHTYPI Sot/Nesër i paraqesin të tria sipas orës.

- Te 1H Reports, “Total done” numëron ID-të unike të detyrave DONE me
  orë përfundimi në intervalin e “Total strikes”. Të dy totalet përdorin
  kufijtë e slotit, me fillim ekskluziv dhe fund inkluziv, në shirit,
  email, Word/PNG/Text dhe tabelën SHTYPI të integruar. Filtrat e pamjes
  nuk i rillogarisin. Pamja “Vetëm Notes” i fsheh të dy numëruesit.
  Te 1H SHTYPI Today, të dy totalet shfaqen në shiritin kryesor dhe në atë
  të tabelës. Totalet, filtri dhe etiketat e strikes në karta përdorin
  intervalin e slotit të fundit të përfunduar. Snapshot-et e ngrira
  lexojnë të dhënat e ruajtura në kufirin e ngrirjes. Për snapshot-et
  e vjetra pa përfundime të ruajtura sipas slotit, “Total done” del me vizë.

- Te “AKTIVITET NGA SLOTET E TJERA”, sloti i planifikuar shfaqet mbi
  titullin, si etiketë më vete. Kontrollo “Pa slot”, preview-n Admin/Staff,
  emailin dhe eksportet HTML, Word, PNG dhe TXT. Kjo etiketë lexohet nga
  dokumenti i 1H Reports edhe kur hapet një eksport nga një snapshot.

- 1H Reports: filtri “Vetëm Notes” përdor `notes_html` për preview dhe
  `notes_only=true` te `/admin/primeflow-1h-reports/preview` për Word/PNG/Text.
  Kopja përfshin vetëm Notes të padiskutuara me të njëjtat rregulla përzgjedhjeje
  si raporti i plotë; nuk shton burime Mira. Kontrollo mënyrat Admin dhe staf,
  çaktivizimin/kalimin te Done/Strikes, rigjenerimin dhe raportin pa Notes.
  Emaili manual/automatik, shkarkimet historike dhe SHTYPI Today/Tomorrow mbeten
  raportet e tyre të plota; ky filtër nuk i ndryshon.

- 1H Reports: shtesat GA (Time Table, GA/HV dhe SHTYPI i integruar) në preview
  JSON/HTML shfaqen vetëm për përdoruesin e autentikuar `gane.arifaj`, pavarësisht
  rolit dhe marrësve të konfiguruar. Kontrollo edhe llogaritë e tjera ADMIN,
  MANAGER dhe STAFF. Word/PNG/Text përdorin dokumentin bazë; emaili i GA ka
  ndarjen e vet sipas marrësit në `primeflow_report_delivery.py`. SHTYPI
  Today/Tomorrow dhe eksporti GA Time Table kanë rrjedha të veçanta.

- Kontrolli i Asistentit GA dërgohet veçmas në adresën e GA pas 1H dhe pas
  raporteve M1 (09:00), M2 dhe M3. Kontrollo oraret e raporteve, praninë e
  vërejtur nga regjistruesi 1H, përgjigjet personale në Discord, M2/M3 PIKAT, lidhjet nga
  transkripti dhe historikun e progresit e të strikes për 08:00/DL AM.
  Emaili ka përmbledhjen e shkurtër në trup dhe raportin e plotë të
  bashkëngjitur. Për 1H/M1 dallon hyrjet e vërejtura nga raportuesit e
  verifikuar në transkript ose formular. Kur mungon lista e hyrjeve, shfaq
  folësit e identifikuar. M2/M3 përdorin përgjigjet individuale. Urgjencat,
  problemet dhe pikat kryesore dallojnë folësin ose autorin nga personat e
  përmendur dhe tregojnë detyrën kur lidhet me burimin. Emrat e lidhur të
  folësve 1H/M1 lexohen nga llogaritë Discord në PrimeFlow për inicialet.
  Për 1H, M1, M2 dhe M3 kontrollo listat me iniciale të raportuesve dhe atyre
  pa raportim individual të verifikuar, si dhe praninë kur ka regjistrim.
  Përgjigjet e përbashkëta në PIKAT mbulojnë detyrën. Për inicialet e një
  raportuesi individual kërkohet burim me autor të identifikueshëm.
  Historiku i dërgimit GA ruan edhe mesazhin e gabimit për diagnostikim.
  Dërgesat GA riprovohen me intervale progresive nga një minutë deri në një
  orë. Planifikuesi rikuperon dërgesat e dështuara me snapshot nga 24 orët
  e fundit edhe pas mesnatës ose rinisjes, me të njëjtin email, bashkëngjitje
  dhe Message-ID. Kontrollo kapërcimin e dërgesave të konfirmuara.
  Kontrollo kontekstin në trupin e emailit dhe në arkiv, citimin burimor në
  raportin e plotë, si dhe rastet me folës ose detyrë të paidentifikuar.
  Mira → Raportet e Ganës dhe API-ja `/ga-assistant/reports`
  lexojnë dërgesat sipas llojit, ditës dhe slotit. Mira → Takimet lidh
  regjistrimin me raportin përkatës sipas ID-së së ruajtur në dërgesë.
  Kontrollo që lidhja ta hapë raportin e duhur dhe që emaili dhe
  bashkëngjitja e arkivuar të përputhen dhe që pamjen ta hapin të gjithë
  përdoruesit e kyçur.
- Mira → Takimet përdor një panel të vetëm për komentet e detyrave në detajet
  e një regjistrimi ZHVILLIM. Kontrollo që paneli të mos përsëritet kur kalon
  midis Përmbledhjes, Shënimeve dhe transkriptit dhe Pikave të takimit.
- Raporti BZ te Mira → Takimet përdor segmentet e ruajtura të 1H ose ZHVILLIM
  dhe fushat e detyrave në PrimeFlow. Kontrollo qasjen, hapjen e segmentit dhe
  të Task Details, zgjedhjen kur ka disa detyra të ngjashme dhe rileximin KO2
  pas një redaktimi. Kontrollet manuale KO1 dhe KO2 ruhen sipas takimit dhe
  llogarisë. Kontrollo rihapjen, rifreskimin dhe gjenerimin nga dy skeda.
  Për 1H me slot të identifikuar, kontrollo që KO1 u jep përparësi detyrave
  të përgjegjësit nga ai slot dhe mund të lidhë edhe një detyrë më të
  përshtatshme nga një slot tjetër. Kandidatët lexohen me qasjen e raportit.
  Kontrollo renditjen Titulli, Pika e diskutuar, Statusi dhe Barazimi në
  tabelën kryesore. Te shënimet, kolona pas titullit shfaq plotësimin e
  propozuar dhe lidhjen te transkripti. Kontrollo arsyen e mospërputhjes në KO1/KO2.
  Për kontrollet e vjetra verifiko etiketën që tregon burimin aktual të statusit.
  Kontrollo ngjyrat e statuseve kundrejt paletës së Common View dhe etiketat
  e barazimit në të dyja tabelat e Mira BZ, në temën e çelur dhe të errët.
  Pranimi i një plotësimi shton tekstin në titull poshtë rreshtit të parë
  dhe bllokut COM. Përdor rrjedhën e redaktimit të titullit, përfshirë sinkronizimin
  e kopjeve dhe shënimeve burimore aty ku aplikohet. Kontrollo titullin në
  Common View, Task Details dhe 1H SHTYPI Today/Tomorrow, refuzimin e një propozimi
  të ndryshuar, klikimet e përsëritura dhe rihapjen e BZ.
  Për një detyrë të lidhur me PX Notes ose PX JAV, provo pranimin nga BZ
  dhe kontrollo shënimin burimor, kopjet e detyrës dhe ruajtjen e COM për
  secilën kopje. Për PX Notes nga email-et, kontrollo shtesën nën titullin EM.
  Kontrollo shenjimin e kaltër të rreshtit Mira BZ në My View të Development,
  Graphic Design dhe Product Content, si dhe në Finance. Hap titullin kur
  pamja fillimisht shfaq vetëm rreshtin e parë dhe kontrollo edhe titujt nga shënimet.
  BZ ME (Takim), Raportimi 1H dhe dërgesat e GA përdorin
  rrjedhat e tyre ekzistuese.
- Njoftimi i DV për transkriptin nis pas ruajtjes READY/SAVED në
  `process_voice_meetings`. Provo Mira 1H, /takimi, Zhvillim, Javor Short dhe
  TAK INT (ID e takimit dhe data e seancës). Kontrollo leximin me MCP, dy
  worker-a njëkohësisht, gabimet e rrjetit dhe ruajtjen e rezultateve Short.
  Mira Host, Regjistrimet dhe Mira Desktop kanë rrugë të veçanta.
  Shih [aktivizimin](mcp-assistant.md#njoftimi-automatik-i-dv).
- ASISTENTI DV në Claude lexon raportet e ruajtura BZ me mjetet
  `list_mira_bz_reports` dhe `read_mira_bz_report`, me OAuth të PrimeFlow,
  lejen M3 dhe rolin menaxher ose administrator. Kontrollo KO1/KO2 të llogarisë
  së lidhur, raportin automatik, datën e takimit dhe lidhjet me PrimeFlow.
  Për një takim pa raport, kontrollo `generate_mira_bz_report` nga karta në
  Claude dhe rihap të njëjtin KO1 në Mira me llogarinë e lidhur. Përdoret e
  njëjta ruajtje e KO1 si në PrimeFlow, përfshirë kërkesat e përsëritura.
  Qasja e versioneve private të Diellzës përdor lejen e vet.
- Raporti automatik i ndryshimeve BZ përdor `MIRA_BZ_AUTOMATIC_ENABLED` në API,
  worker dhe botin kryesor Discord. Regjistruesi ruan gjendjen para seancës,
  worker-i krahason detyrat e lidhura me transkriptin dhe ruan konfirmimet sipas
  përgjegjësit dhe versionit të ndryshimit. Kontrollo Mira → Takimet → Raporti
  BZ dhe listën personale në 1H-në aktive, njoftimin PrimeFlow, kanalin privat
  Discord, përsëritjen pas dështimit dhe bartjen kur mbetet sqarim. Regjistrimet
  pa gjendje fillestare përdorin raportin manual.
- Njoftimi automatik i deployment-it në Discord përdor workflow-n dhe
  `backend/scripts/notify_discord_deploy.py`: lexon lidhjet aktive dhe dërgon
  paralajmërimin 7 minuta në kanalet personale para migrimeve/rinisjeve.
  Përfundimi njoftohet pas kontrolleve të deployment-it, dështimi veçmas;
  `/push` manual mbetet i ndarë. Nuk bllokon redaktimin në faqet e aplikacionit.
  Shih [njoftimet e deployment-it](discord-deployment-notices.md).

- Apliko migrimet në prodhim nga workflow `Primex Auto Deploy` pas push-it në
  `main`. Për ndryshime të backend-it, `plan` kontrollon grafin dhe lexon
  skemën e revizionet aktive të databazës nga i njëjti snapshot. Kur ka migrime
  në pritje, rikthen vetëm skemën në një PostgreSQL të përkohshëm në runner dhe
  ekzekuton të gjithë rrugën `alembic upgrade head` për commit-in e deploy-it.
  Një dështim ndal deploy-in para build-it. Para migrimit real kontrollohet
  që revizionet në prodhim ende përputhen me ato të provës. PostgreSQL i provës
  përdor mjetet e të njëjtit version kryesor në runner. Për instalime në një
  rrugë tjetër përdoret `MIGRATION_POSTGRES_BIN`. Nëse revizioni aktiv mungon
  në Git, rikthe migrimin dhe verifiko skemën. Për një migrim të ri,
  sinkronizo `main` dhe kontrollo `alembic heads` para zgjedhjes së
  `down_revision`. Kur dy degë kanë migrime, vendos migrimin ende të
  paaplikuar pas atij të publikuar. Nëse të dy revizionet janë aplikuar diku,
  ruaji të dy ID-të dhe shto një revizion bashkues. Për migrimet që ndryshojnë
  të dhëna, shto teste me rreshta shembull. Prova e skemës nuk kopjon rreshtat
  e prodhimit. Kontrolli në GitHub vazhdon të provojë 0232/0233 me të dhëna prove.

- Integrimi i jashtëm NEWS-PX merr GA Time Table nga printimi ditor i Admin
  Tasks dhe `/api/exports/ga-time.xlsx` për email-et 07:00/21:00
  (Europe/Budapest). Ndryshimet në datë, kolonat, selektorët e printimit,
  autentikim ose rrugët e serverit kërkojnë kontroll të PDF/Excel në News.
  Binding-u dhe cache-i privat ruhen jashtë aplikacionit; zhvendosja e checkout-it
  nuk i zhvendos automatikisht. Shih
  [kontrollin dhe rikuperimin e integrimit](ga-news-integration-recovery.md).

| Zona | Skedarët kryesorë |
|---|---|
| Taska dhe modelet e të dhënave | <code>backend/app/api/routers/tasks.py</code>, <code>backend/app/schemas/task.py</code>, <code>frontend/src/lib/types.ts</code>, <code>frontend/src/components/task-edit-dialog.tsx</code> |
| My View dhe departamentet | <code>frontend/src/app/(app)/departments/{development,graphic-design,project-content-manager,finance}/department-kanban.tsx</code> |
| Common View | <code>frontend/src/app/(app)/common/page.tsx</code>, <code>backend/app/api/routers/common_view.py</code> |
| SHTYPI Today / Tomorrow | <code>frontend/src/app/(app)/today-print-report/page.tsx</code>, <code>frontend/src/app/(app)/tomorrow-print-report/page.tsx</code>, <code>backend/app/services/tomorrow_print_report.py</code>, <code>backend/app/services/today_print_report_freeze.py</code> |
| 1H Reports | <code>frontend/src/app/(app)/admin/1h-reports/page.tsx</code>, <code>backend/app/services/primeflow_report.py</code> |
| Pikat e hapura nga stafi për GA | Seksioni është hequr nga M1, M2, M3 dhe nga pamjet e stafit dhe menaxhimit në 1H Reports. Email-et dhe eksportet e 1H/M1/M2/M3 dhe ASIST GA – DET GA kanë paraqitje të veçanta. |
| PX Notes dhe PX JAV | <code>frontend/src/components/px-notes-workspace.tsx</code>, <code>frontend/src/app/(app)/next-week-plan/page.tsx</code>, <code>backend/app/api/routers/ga_notes.py</code>, <code>backend/app/api/routers/plan_notes.py</code>, <code>backend/app/services/ga_note_task_instances.py</code> |
| Takimet | <code>backend/app/api/routers/meetings.py</code>, <code>backend/app/services/meeting_occurrence.py</code>, <code>backend/app/services/meeting_system_tasks.py</code>, <code>backend/app/services/meeting_cancellation.py</code>, <code>frontend/src/components/daily-report-meetings-table.tsx</code> |
| Takimet / shënimet | <code>backend/app/api/routers/meeting_notes.py</code>, <code>backend/app/models/meeting_note.py</code>, <code>frontend/src/app/(app)/meetings/</code>, <code>frontend/src/components/meeting-notes/</code>, <code>frontend/src/lib/meeting-notes.ts</code> |
| Projektet | <code>backend/app/api/routers/projects.py</code>, <code>frontend/src/app/(app)/projects/[id]/page.tsx</code>, <code>frontend/src/app/(app)/projects/{dev,pcm,design}/[id]/page.tsx</code> |
| M1 / M2 / M3 | <code>backend/app/services/morning_report.py</code>, <code>backend/app/services/after_break_report.py</code>, <code>backend/app/services/meetings_report.py</code> dhe faqet përkatëse në frontend |
| PIKAT PËR RAP | <code>backend/app/services/m1_reporting_points.py</code>, <code>backend/app/services/m2_reporting_points.py</code>, <code>backend/app/services/m3_reporting_points.py</code>, <code>frontend/src/components/m*-reporting-points-view.tsx</code> |
| Planifikimi dhe realizimi | <code>backend/app/api/routers/planners.py</code>, <code>backend/app/services/daily_report_logic.py</code>, <code>backend/app/services/daily_realization_live.py</code>, <code>frontend/src/app/(app)/weekly-planner/page.tsx</code>, <code>frontend/src/app/(app)/realization/</code> |
| Eksportet dhe dukshmëria e Notes | <code>backend/app/api/routers/exports.py</code>, gjeneruesi përkatës i raportit, <code>backend/app/services/report_note_visibility.py</code> |

Shtigjet me <code>{...}</code> ose <code>*</code> janë grupe skedarësh; zgjidh implementimin konkret
që prek ndryshimi. Mos u mbështet vetëm në këtë inventar nëse kodi ka ndryshuar.
