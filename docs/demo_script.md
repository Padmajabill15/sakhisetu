# Demo script (3 minutes)

The guide's §21 was not available, so this follows the repository's actual features. Say plainly at the
start: **this is a research prototype with no real data and no model. Where something is blocked, we show
that it is blocked.**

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
| 2:15 | Dashboard: Overview, then Threshold Evaluation. | "BLOCKED: waiting for authorized NFHS-5 data and a validated model. We show no metrics because none are real." |
| 2:35 | Click Fairness, What-if, Explainability quickly. | "Each is BLOCKED and shows no numbers. What-if is labelled scenario analysis, not causal effect." |
| 2:50 | README limitations / [step_completion_report](../reports/step_completion_report.md). | "Blockers: authorized data, approved target, trained model, translation review, clinical sign-off. Next: obtain those." |

If asked for accuracy or performance: "There are none. Any number would be invented."
If the browser asks to install the app, accept it and show it opening offline.
