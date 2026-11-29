# Ella 2027 — Current Architecture Map

This is a source-derived map, not a proposed redesign.

## Runtime shape

- **Frontend:** React 19 + Vite + TypeScript; Wouter routing; Clerk React; React Query; Radix UI components.
- **API:** Node.js + Express 5 + TypeScript.
- **Database:** PostgreSQL via Drizzle ORM and shared workspace packages.
- **Authentication:** Clerk; API routes derive user identity from authenticated request context.
- **Background work:** database-backed studio job records and a worker orchestration module in `studioJobs.ts`.
- **Media pipeline:** provider adapters in `mediaGeneration.ts`; asset storage abstraction in `studioAssets.ts`; MP4 composition via FFmpeg in `videoExport.ts`.
- **AI planning/continuity:** script JSON parsing, scene/character normalization, director continuity rules and scene audits in `studioJobs.ts` / `autonomousStudio.ts`.
- **External GPU:** Kaggle/Colab worker integration is represented by `ellaKaggleStudio.ts` and worker-specific API routes. Its production readiness must be proven with a full live job, not just worker heartbeat.

## Main flow

```text
React Studio
  -> Clerk-authenticated Express API
  -> PostgreSQL (projects, scenes, provider keys/settings, jobs)
  -> job orchestration (studioJobs)
      -> text provider for script/storyboard
      -> image/video/voice provider adapter
      -> optional Kaggle GPU worker for video
      -> asset storage abstraction
  -> FFmpeg/ffprobe export
  -> downloadable MP4
```

## Important boundaries

- A provider appearing in the catalog is not proof its adapter is implemented.
- A configured key is not proof it is valid or has quota.
- A worker heartbeat is not proof a generated file is valid, uploaded and attached to the correct scene.
- A successful synthetic FFmpeg test is not proof a complete real project export is correct.
- Continuity prompt rules are not equivalent to reference-image conditioning or guaranteed character identity.

## Proposed test seams

1. Script planner: source-story preservation, valid JSON, scene count, durations and character IDs.
2. Job queue: exact project/scene/provider association; idempotency; duplicate suppression; retries.
3. Provider adapters: request schema, response classification, quota/rate-limit rotation and timeout.
4. Worker bridge: claim, heartbeat, result upload, authentication, callback, asset persistence and cleanup.
5. Asset store: upload/read/delete, content type, size limits and persistence after redeploy.
6. Export: ffprobe validation, total duration, audio presence, subtitle timing, frame rate and aspect ratio.
7. UI: authenticated happy path and failure recovery at desktop and iPhone breakpoints.

## Change-control constraints

- Do not modify API keys, secret names, provider credentials or production environment variables.
- Do not trigger paid generation or alter production storage without explicit approval.
- Keep audit and proposed implementation on a dedicated branch; do not merge to `main` automatically.
