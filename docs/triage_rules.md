# Offline triage rules

**Status: DRAFT. Not reviewed by a clinician. Research prototype, not for real patient care.**

`pwa/js/triage.js` sorts a follow-up into *urgent*, *soon* or *routine* with fixed rules. It is not AI or a trained
model: it gives no score, probability or diagnosis, and it runs entirely on the device. The model adapter in
`pwa/js/risk.js` is separate and still answers *unavailable*.

## Rules

The highest level reached by any rule wins. A normal value never cancels a warning from another rule.

| Finding | Level | Basis |
|---|---|---|
| Any of the 7 danger signs on the form | Urgent | [1], [2], [3]; see choice 1 |
| Upper BP 160 or more, or lower BP 110 or more | Urgent | [1] lists very high BP as a danger sign needing immediate referral |
| Upper BP 140 or more, or lower BP 90 or more | Soon | [1], [2]: hypertension; repeat BP, test urine, refer to the Medical Officer |
| Haemoglobin below 7 g/dL | Urgent | Severe anaemia in [1], [4], [5]; see choice 2 |
| Haemoglobin 7 to 10.9 g/dL | Soon | Anaemia in [1], [5]; see choice 3 |
| Pale inner lower eyelid | Soon | [1], [2]: check for pallor and measure haemoglobin |
| None of the above | Routine | Always shown with "this does not mean the woman is safe" |

BP, haemoglobin or eyelid colour left blank is listed as *Not checked today*; it is never treated as normal.

## Choices that go beyond the sources (a clinician must confirm these)

1. **All danger signs are urgent.** The guides send some (such as fever and reduced movements) to a 24-hour PHC rather
   than a referral hospital. The app does not separate the two.
2. **Haemoglobin below 7 is urgent at any stage.** The guides vary the place of referral with weeks of pregnancy.
3. **One limit of 11 g/dL for all trimesters**, as in the Indian guides. WHO [4] uses 10.5 in the second trimester,
   so the app may flag slightly more women.
4. **"Arrange today"** for *soon* is our wording; the guides say refer without giving a time.
5. **One BP reading is enough to flag.** Diagnosis needs a repeat reading, which the advice asks for.
6. **First aid during a fit:** [1] mentions a mouth gag after the fit for trained ANMs. The app only says to put nothing
   in the mouth. "Do not hold her down", not massaging the belly, no heavy blankets, no water tablets, removing tight
   rings, and the 108/102 ambulance numbers are general advice, not taken from these guides.
7. The possible causes are common ones only, not a full list.

## The eyelid check

The worker looks and chooses a colour. The app does not use the camera or analyse a photo. Judging paleness by eye
misses many cases, so a pink eyelid never cancels a low haemoglobin reading and the app still asks for a blood test.

## Sources read

1. Government of India, *Guidelines for Ante-Natal Care and Skilled Attendance at Birth by ANMs and LHVs*
   ([copy](https://nhmmeghalaya.nic.in/guidelines/gfac.pdf)): BP, pallor, danger signs, convulsions, bleeding, anaemia, IFA.
2. Government of India, *Guidelines for Antenatal Care and Skilled Attendance at Birth by ANMs/LHVs/SNs*
   ([copy](https://nhmodisha.gov.in/wp-content/uploads/2024/03/Guidelines-for-ANC-and-SAB-by-ANMsLHVsSNs.pdf)):
   swelling, BP, fetal movements, IFA not with tea, coffee, milk or calcium.
3. Government of India, [*My Safe Motherhood* booklet](https://nhm.gov.in/images/pdf/programmes/maternal-health/guidelines/my_safe_motherhood_booklet_english.pdf):
   danger signals, diet, rest, birth planning.
4. WHO, *Guideline on haemoglobin cutoffs to define anaemia* (2024), Tables 2 and 3
   ([copy](https://hmhb.micronutrientforum.org/wp-content/uploads/2024/03/9789240088542-eng.pdf)).
5. Government of Delhi, [*SOPs on Prevention and Management of Anaemia*](https://hfw.delhi.gov.in/sites/default/files/FW/circulars-orders/anaemia_sop_2024.pdf) (2024), Annexure G.

**Not read:** the June 2026 *Anemia Mukt Bharat Abhiyaan* operational guidelines (the official download failed). Source 1
is an older edition. Check both the anaemia rules and the ANM guide against the current versions during clinical review.

## Changing a rule

Edit `LIMITS` or the rules in `triage.js`, this table and the tests in `pwa/tests/unit.test.mjs` together, then bump
`CACHE_VERSION` in `sw.js`.

## Review

| Reviewer (name, role) | Date | Decision | Changes needed |
|---|---|---|---|
| PENDING | | | |
