# Demo script (3 minutes)

Follows guide §21 and the repository's actual features. Say plainly at the start: **this is a research
prototype. The NFHS-5 woman-level model is blocked (no authorized data or clinical sign-off yet). Results shown
come from public data and are labelled as such.**

Setup: `make serve-pwa` (or `python -m http.server 8080 --directory pwa`) and open http://localhost:8080 in
Chrome; in a second terminal `streamlit run dashboard/app.py`. Use synthetic names only.

| Time | Do | Say |
|---|---|---|
| 0:00 | Slide or README: purpose. | "Help ASHA workers record pregnancy follow-ups and prioritise review. A triage aid, never a diagnosis." |
| 0:20 | PWA home. Point at the banner and disclaimer. | "The banner says no risk model exists. Everything stays on this phone." |
| 0:35 | Register "Demo A", age 24. Add a follow-up: 28 weeks, BP 150/100, tick *Severe headache*. Save. | "Only a nickname and age are stored. Validation is in the user's language." |
| 1:05 | Review screen. | "**Model unavailable.** No score, no label. It lists the sign recorded and says refer promptly, because that is standard advice, not AI." |
| 1:25 | Switch language to Hindi, then back. | "Five languages. Four are drafts awaiting native-speaker review." |
| 1:40 | Chrome DevTools: Network → Offline, reload. Open Saved records. | "Works offline. Records are marked *Saved on this device only*; nothing is synchronized." |
| 1:55 | Click **Export records**, then **Clear all records** (two confirmations). | "The worker can keep a copy and wipe the device. Browser storage can be lost, so the app says so." |
| 2:05 | Dashboard → District analytics, Karnataka, first-trimester ANC; pick Belgaum. | "Real NFHS-5 district estimates from the public fact sheets — aggregate only, with small-sample values flagged. Spot check against the official PDFs: show its status." |
| 2:20 | Public benchmark (UCI) → Evaluation, Explainability, What-if. | "A real model on a public dataset from Bangladesh. 562 of 1,014 rows were exact duplicates, removed before splitting to avoid leakage. Not NFHS-5, not clinically validated." |
| 2:40 | Threshold Evaluation / Fairness pages. | "The NFHS-5 model pages stay BLOCKED until authorized data and clinical sign-off exist." |
| 2:50 | README limitations / [step_completion_report](../reports/step_completion_report.md). | "Blockers: authorized data, approved target, trained model, translation review, clinical sign-off. Next: obtain those." |

If asked for accuracy or performance: quote only `reports/public_benchmark_results.md`, always with "on the UCI
public benchmark, test set of 91 records" — never as SakhiSetu or NFHS-5 performance.
If the browser asks to install the app, accept it and show it opening offline.
