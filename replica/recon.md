# Ella 2027 — Replica Reconnaissance

**Status:** Phase 1 (Recon) — source inspection complete; live authenticated UI inspection pending.  
**Branch:** `audit/replica-skill-ella2027`  
**Baseline:** `main` at `8f0b42632c24fbe51763b7a6584d57ced6ad2ebb`  
**Scope:** Analyze Ella's existing product and workflows. This is an audit, not a clone of a third-party product.

## Product summary

Ella 2027 is an Arabic-first AI film/video production studio. The intended journey is: premise → story/script → character bible → storyboard/scenes → image/video assets → narration/audio/subtitles → editable timeline → MP4 export. It has a three-column studio on desktop and a responsive mobile workflow, with provider/key management and explicit cost approval.

## Evidence reviewed

- `artifacts/ai-video-studio/src/App.tsx` (large main UI module; 491 KB)
- `artifacts/ai-video-studio/package.json` (React 19, Vite, Wouter, Clerk, Radix UI, React Query)
- `artifacts/api-server/src/routes/studio.ts` (project, scene, provider, media, export routes)
- `artifacts/api-server/src/routes/generation.ts` (per-scene image/video/voice job queueing)
- `artifacts/api-server/src/lib/studioJobs.ts` (script planning, job orchestration, provider selection/failover)
- `artifacts/api-server/src/lib/mediaGeneration.ts` (provider calls, asset download/validation)
- `artifacts/api-server/src/lib/videoExport.ts` (FFmpeg composition and media validation)
- `artifacts/api-server/src/lib/autonomousStudio.ts` (continuity rules, scene audits, export-quality checks)
- `TECHNICAL_AUDIT.md`, `PROGRESS.md`, and `.agents/memory/ai-cinema-studio-scope.md`

## Main user journeys found in code

1. **Project creation and planning:** user enters a premise; script generation produces scenes, character records and production metadata. The local plan documented in PROGRESS is explicitly not AI analysis; actual script generation requires a configured text provider.
2. **Scene production:** each scene can receive image, video and voice jobs. Queueing checks scene ownership, provider compatibility and explicit charge approval. AI Horde additionally requires explicit consent to share prompts/images.
3. **Provider management:** provider credentials are encrypted server-side; status, priority, cooldown and optional rotation/failover are represented in code. The provider registry includes multiple text/image/video/audio integrations, but catalog visibility must not be confused with a working integration.
4. **Continuity:** a character bible and director continuity rules exist. Automated continuity audit checks character IDs, location, lighting and missing scene action. These checks do not prove visual identity consistency in generated video.
5. **Export:** FFmpeg composes scene assets, narration, subtitles and audio into MP4; ffprobe validates output. A successful synthetic export test is not evidence that every real provider asset or full project export succeeds.
6. **Persistence:** project/job metadata is stored in PostgreSQL. `studioAssets.ts` supports Cloudinary when all three `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and `CLOUDINARY_API_SECRET` variables are configured; otherwise it falls back to local `generated-artifacts`. Durability therefore depends on Render environment configuration and a successful Cloudinary write/read test.

## Findings — strengths

- Clear end-to-end film-production concept rather than a single prompt-to-video screen.
- Per-scene job queue and ownership checks are implemented.
- Explicit charge approval is required before paid generation.
- Provider credentials are encrypted; raw keys are not returned to the UI (per the technical audit).
- Provider selection, cooldown and failover logic exist.
- Character continuity rules and scene-level continuity checks exist.
- FFmpeg export path validates media and can produce MP4.
- Mobile-first UX requirements are recorded, and prior audit documents a responsive landing page.

## Findings — highest-risk gaps

### P0 — Must verify before claiming production-ready
- **Real authenticated end-to-end workflow not proven:** the existing technical audit explicitly says login and internal studio pages were not interactively tested with an authenticated user.
- **Real generation providers not proven:** provider integrations were not tested with live credentials; configured catalog entries may be unconnected.
- **Durable media storage:** the technical audit says generated assets live under local `generated-artifacts`; redeploy or disk loss may break saved projects. Verify Cloudinary/object storage configuration and the full read/write path before changing storage.
- **Video worker contract:** test claim → generation → upload → callback/result → asset persistence → scene status with a real worker session. Do not infer success from a health endpoint alone.

### P1 — Product quality and reliability
- **Story fidelity:** the script planner must preserve source events, relationships, props and chronology; enforce scene-to-source-event traceability and add validation before enqueue.
- **Motion fidelity:** text prompts alone cannot guarantee restrained hands, natural movement or character identity. The actual provider/model conditioning capabilities must be tested separately.
- **Provider capability truthfulness:** distinguish available, connected, configured, tested and successfully used states in the UI.
- **Progress and ETA:** verify job progress is monotonic, timestamps are persisted, and retries do not reset elapsed-time reporting.
- **Batch jobs:** confirm each scene gets its own scene-specific job input and output; test 5/6/10-scene batches to catch first-scene duplication.
- **Export completeness:** verify audio duration, subtitle timing, transitions, aspect ratio, frame rate and output duration against the project timeline.

### P2 — Maintainability
- `App.tsx` is approximately 491 KB; split by workflow/feature only after tests and behavior baselines exist.
- Add contract tests for provider adapters and worker payloads.
- Add deterministic integration fixtures for storyboard parsing, multi-scene job creation, failover and export.

## Current limitations of this reconnaissance

- The Render URL could not be opened by the inspection browser in this run.
- No authenticated browser session was available.
- No live provider key was used and no generation request was submitted, to avoid consuming user credits.
- No files, secrets, provider settings, database records or production services were modified.
- Conclusions about live UI behavior remain unverified until a real authenticated smoke test is performed.

## Recommended next sequence

1. Obtain a read-only authenticated browser session for the deployed app, or run the same checks in a safe staging environment.
2. Run a no-charge smoke test: login, create a draft project, inspect storyboard, create a scene, verify provider states and inspect job history; stop before any paid generation.
3. Run automated tests against mocked providers for scene-specific batch jobs, retry/failover, job progress and export.
4. Verify durable asset storage and the Kaggle worker lifecycle without changing keys or production settings.
5. Only then produce an architecture plan and a prioritized implementation PR. Keep all changes on this audit branch until reviewed.
