# Udhëzime për punën në këtë projekt

## Kontrolli i konflikteve para commit-it, push-it dhe deploy-it

- Para commit-it, kontrollo `git status`, ndryshimet e staged dhe
  `git diff --cached --check`. Për punë që do të publikohet, merr më parë
  `main` aktual me `git fetch origin main` dhe kontrollo ndryshimet e kolegëve.
- Para push-it, kontrollo sërish majën e `main`. Krahaso të dyja anët e
  ndryshimit me `git merge-tree --write-tree origin/main HEAD`. Nëse del
  konflikt, integro ndryshimet e kolegëve, zgjidhe në degën e punës dhe
  përsërit kontrollet para push-it. Kontrollo edhe mbivendosjet logjike kur
  Git mund t'i bashkojë skedarët. Ruaj ndryshimet e përdoruesit dhe të kolegëve.
- Për Alembic, krahaso numrin, `revision` dhe `down_revision` e migrimit të
  ri me `main`. Zgjidh një numër të lirë, kontrollo që grafi i bashkuar ka
  vetëm një head dhe provo kalimin PostgreSQL para deploy-it. Ndrysho ID-në
  vetëm për një migrim lokal të papublikuar. Për migrime të aplikuara ruaj
  ID-të dhe përdor një migrim bashkues ose korrigjues.
- Aktivizo hook-et e repos një herë në çdo klon me
  `git config --local core.hooksPath .githooks`. `pre-commit` kontrollon
  çfarë është staged. `pre-push` kontrollon bashkimin e commit-it që po
  dërgohet me `main` aktual dhe grafikun Alembic kur push-i sjell migrime.
  Përdor varësitë e backend-it për kontrollin lokal të migrimeve.
- GitHub Actions verifikon grafikun dhe ekzekuton provën e migrimeve në
  PostgreSQL para deploy-it. Zgjidh dështimet në kod dhe rixhiro kontrollet
  para se të vazhdosh me publikimin.

## Ndryshimet në faqet e lidhura

Për ndryshime funksionale ose vizuale në aplikacion, lexo pjesën përkatëse të
[hartës së ndikimit dhe kontrolleve](docs/change-impact-checklist.md).

- Identifiko kategorinë e ndryshimit dhe faqet, API-të, raportet dhe eksportet që
  e përdorin të njëjtën të dhënë ose sjellje. Verifiko varësitë në kodin aktual.
- Para implementimit, kërko edhe variantet e të njëjtit funksion që kanë kod ose
  konfigurim të veçantë. Përfshi botët, mënyrat e nisjes dhe proceset në sfond
  kur lidhen me kërkesën. Emërtoji dhe pyet për shtrirjen sapo t'i verifikosh,
  edhe kur ndryshimi në njërin variant nuk përhapet te të tjerët. Për një model
  transkriptimi në Discord, kontrollo veçmas Mira Host, Mira 1H, Mira Zhvillim,
  `/takimi`, Mira Javor Short dhe Mira Takime Interne. Kontrollo edhe
  Regjistrimet dhe Mira Desktop kur kërkesa mbulon transkriptimin e takimeve.
- Për çdo ndryshim funksional ose vizual në aplikacion, njofto përdoruesin për
  faqet dhe raportet e tjera të prekura, pasi të verifikosh lidhjet në kod dhe
  para përgjigjes përfundimtare. Kjo vlen edhe për ngjyra, CSS, filtra, etiketa
  dhe printim; mos e anashkalo si “ndryshim lokal” ose “vetëm vizual”.
- Kur ka vende të tjera të prekura dhe shtrirja atje nuk është miratuar tashmë,
  pyet një herë, shkurt, duke i emërtuar konkretisht. Pyetja kërkohet edhe nëse
  përdoruesi ka përmendur vetëm faqen fillestare:
  **“Ky ndryshim prek edhe [faqet]. Dëshiron ta zbatojmë edhe atje, apo t'i lëmë
  vetëm për kontroll?”**
- Përmendja e një faqeje të vetme nuk përjashton vetvetiu faqet e lidhura.
  Nëse përdoruesi thotë shprehimisht “vetëm Common View” ose kufizon ndryshe
  shtrirjen, respektoje pa pyetur përsëri; megjithatë trego shkurt ndikimin te
  vendet e tjera dhe se ato nuk u ndryshuan.
- Nëse përdoruesi ka kërkuar zbatim gjithkund ose e ka miratuar tashmë shtrirjen,
  vazhdo pa kërkuar konfirmim përsëri dhe trego ku zbatohet. Përfundo punën e
  pavarur të autorizuar ndërsa pret përgjigjen për pjesën shtesë; mos e zgjero
  implementimin në vende të pamiratuara. Nëse nuk gjenden vende të tjera të
  prekura, thuaje shkurt dhe mos bëj pyetje pa nevojë.
- Për shembull, për ndryshimin e ngjyrës së BLL në Common View, kontrollo edhe
  paraqitjen dhe printimin përkatës në 1H SHTYPI Today/Tomorrow dhe raportet që
  shfaqin BLL. Mos deklaro përhapje automatike kur stilet janë të veçanta.
- Leximi ose përditësimi i hartës nuk e zëvendëson njoftimin dhe pyetjen ndaj
  përdoruesit. Mos e mbyll punën pa këtë komunikim kur ka ndikim të lidhur.
- “Vetëm për kontroll” do të thotë verifikim pa zgjeruar implementimin. Raporto
  mospërputhjet; mos e paraqit kontrollin e papërfunduar si të kryer.
- `Department Views` përfshin Development, Graphic Design dhe Product Content;
  kontrollo secilin implementim dhe mënyrën My View kur aplikohet. Finance është
  kontroll më vete. `M1 / M2 / M3` kërkon kontroll të të tre raporteve përkatëse.
- Në fund jep shkurt çfarë u ndryshua, ku u kontrollua dhe çfarë mbetet për kontroll.
  Kur zbulohet një varësi e re, përditëso hartën që të mos harrohet herën tjetër.

Këto udhëzime ruajnë marrëveshjen me përdoruesin për kontrollin e ndryshimeve
ndërmjet faqeve. Kërkesa konkrete e përdoruesit përcakton shtrirjen e punës.

## Përputhja e kontrolleve dhe etiketave

- Para se të shtosh një fushë, filtër, buton ose zgjedhje, gjej ku përdoret
  tashmë i njëjti funksion. Ripërdor komponentin kur është i përbashkët dhe
  ndiq të njëjtën etiketë, renditje dhe sjellje.
- Nëse ka disa variante ose kërkohet një model i ri, pyet përdoruesin se
  cilin variant do të përdorë dhe në cilat faqe duhet zbatuar. Kur ekziston
  një standard i miratuar, zbatoje drejtpërdrejt dhe pyet vetëm për shtrirjen
  në faqe të tjera sipas rregullit të mësipërm.
- Për zgjedhjen që mbulon AM dhe PM, formulari i Short përdor `All day`,
  si Task Details dhe redaktuesi i PX Notes.

## PX Notes nga email-et

Kur përdoruesi kërkon të krijosh një PX Note nga një email, zgjidh prefiksin
sipas kutisë ku është pranuar emaili:

| Kutia | Prefiksi |
| --- | --- |
| `info@primexeu.com` | EM INFO PX |
| `it@forestdream.de` | EM IT |
| `info@homeface.de` | EM HF |
| `primex.eu@gmail.com` | EM PX EU |

Përdor titullin `PREFIKSI: 08:00 KLIENTI OSE PROJEKTI`, me orën standarde
`08:00` dhe emrin e klientit ose projektit me shkronja të mëdha, p.sh.
`EM INFO PX: 08:00 PURIS – HOME24`. Në kryerresht përmblidh shkurt kërkesën
e klientit. Rendit hapat konkretë me `1)`, `2)`, `3)` sipas radhës së
realizimit. Përfshi vetëm veprime që mbështeten nga kërkesa e emailit.
