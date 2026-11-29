# Ella 2027 — Risk / Bug Register

This register separates **source-confirmed design risks** from **runtime defects**. No item below is labelled a reproduced runtime bug unless it was actually reproduced.

| ID | Severity | Type | Finding | Evidence | Required action | State |
|---|---|---|---|---|---|---|
| ELLA-001 | S1 | Deployment risk | Asset persistence is conditional: Cloudinary is used only when all three Cloudinary env vars exist; otherwise files fall back to local disk. | `studioAssets.ts` | Verify Render env configuration and Cloudinary upload/read/redeploy in staging. | Open / runtime unverified |
| ELLA-002 | S1 | Integration risk | Kaggle worker heartbeat alone does not prove a full generated MP4 is uploaded and attached to its originating scene. | `kaggleWorker.ts`, `ellaKaggleStudio.ts` | Run mocked end-to-end worker contract then one explicitly approved real scene. | Open / runtime unverified |
| ELLA-003 | S1 | Product limitation | Text-only prompts cannot guarantee hand motion, exact story action or character identity in the generated video. | model conditioning boundary; prompt rules in `studioJobs.ts` | Evaluate image-to-video/reference conditioning and measure single-scene results. | Known limitation |
| ELLA-004 | S1 | Verification gap | Authenticated internal studio flows and live provider keys have not been independently smoke-tested in this run. | Existing `TECHNICAL_AUDIT.md` | Run Gate 1 and approved provider test. | Open |
| ELLA-005 | S2 | Reliability risk | Batch generation has source-level sequential queue logic, but 5/6/10-scene scene-to-output isolation needs runtime contract tests. | `studioJobs.ts`, `generation.ts`, existing regex tests | Add deterministic worker/job fixture and verify each output's sceneId. | Open |
| ELLA-006 | S2 | UX risk | Progress/ETA behavior needs monotonicity and retry timing tests; no regression proof was available in this audit. | job orchestration and user-reported prior behavior | Add attempt-aware elapsed-time test and UI test. | Open |
| ELLA-007 | S2 | Integration risk | Provider catalog presence can be mistaken for an actually configured, connected, quota-available provider. | provider registry + technical audit | Show separate configured/tested/connected/available states. | Open |
| ELLA-008 | S2 | Export verification | Existing synthetic FFmpeg test does not prove a full real project export with narration and subtitle sync. | `videoExport.ts`, technical audit | Run Gate 6 using deterministic fixture assets. | Open |
| ELLA-009 | S3 | Maintainability | Main React UI module is about 491 KB, making changes and regression review harder. | `App.tsx` file size | Split only behind passing behavior tests; no broad refactor now. | Backlog |
| ELLA-010 | S3 | Test quality | Several current tests are source-regex assertions; they prove strings/wiring exist, not runtime semantics. | `local-video-worker.test.mjs`, `manual-studio.test.mjs` | Add behavior/contract tests using mocked DB and worker. | Open |

## Release blockers

- ELLA-001 until durable storage is verified for the deployed environment.
- ELLA-002 until a worker output is verified end-to-end.
- ELLA-004 before claiming full production readiness.
- ELLA-005 before relying on large batch generation.

## Safety constraints

- Never commit secrets, tokens, API keys, or production environment values.
- Never run a paid generation request without explicit approval for provider, model, scope and spend.
- Do not modify the main branch or Render production settings from this audit.
