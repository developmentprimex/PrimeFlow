# API për FinEx (vetëm lexim)

FinEx lexon stafin, mungesat, vonesat dhe pushimin vjetor. Të gjitha adresat janë `GET` nën
`https://api-flow.primexeu.com/api/integrations/finex`. Asnjëra nuk shkruan në PrimeFlow.

## Çelësi

- `FINEX_API_KEY`: të paktën 32 shenja të rastit. Bosh ose më i shkurtër: të gjitha kërkesat marrin `401`.
- Dërgohet si `Authorization: Bearer <çelësi>` dhe hap vetëm këto adresa.
- Në server vendoset si GitHub Actions secret `FINEX_API_KEY`; deploy-i e shkruan në konfigurim. Një secret i zbrazët
  nuk e fshin vlerën e instaluar: për ta çaktivizuar çelësin, zëvendësoje me një tjetër.
- I njëjti çelës vendoset në FinEx te *Cilësimet → PrimeFlow*.

## Adresat

| Adresa | Përgjigjja |
| --- | --- |
| `/health` | `{"ok": true, "service": "primeflow"}` |
| `/staff` | `{"staff": [{id, username, full_name, email, department_code, is_active}]}`, edhe joaktivët |
| `/absences?from=YYYY-MM-DD&to=YYYY-MM-DD` | regjistrimet që prekin periudhën, deri në 366 ditë |
| `/leave-balances` | bilanci i sotëm i pushimit vjetor për stafin aktiv |

### `/absences`

`{from, to, absences: [...], unreadable_entries}`. Çdo rresht ka `id`, `user_id`, `all_staff`, `type`, `from`, `to`,
`full_day`, `start_time`, `end_time`, `late_minutes` dhe `status` (`pending` ose `approved`; të refuzuarat nuk dërgohen).

| `type` | Kuptimi |
| --- | --- |
| `absence` | mungesë; `full_day` sipas rregullit të raporteve (nga 08:00 ose më herët deri në 16:00 ose më vonë) |
| `late` | vonesë; `late_minutes` është `null` kur nuk është shënuar ora e ardhjes |
| `annual_leave` | pushim vjetor |
| `unpaid_leave` | pushim pa pagesë |
| `special_leave` | pushim tjetër i posaçëm, pa e treguar llojin |
| `company_holiday` | festë PX |

- Kur `all_staff` është `true`, `user_id` është `null` dhe regjistrimi vlen për të gjithë.
- `unreadable_entries` numëron regjistrimet, në çdo periudhë, me datë ose orë që nuk lexohet.
- Një regjistrim i fshirë ose i refuzuar nuk kthehet më: FinEx duhet ta rilexojë tërë periudhën, jo vetëm të rejat.
- Festat PX nga Outlook dalin pasi të jenë sinkronizuar në PrimeFlow.

### `/leave-balances`

`{as_of, balances: [{user_id, baseline_date, baseline_days, accrued_days, used_days, remaining_days, eligible_from}]}`.
Është e njëjta llogaritje si te faqja e pushimit vjetor. `used_days` përfshin edhe pushimet e ardhshme të miratuara.

## Privatësia

Shënimet, arsyet dhe lloji i pushimit të posaçëm (p.sh. mjekësor) nuk dërgohen kurrë.
