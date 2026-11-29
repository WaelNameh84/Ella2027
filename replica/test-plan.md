# Ella 2027 — Verification Plan

**Purpose:** Turn the reconnaissance into repeatable acceptance tests. No paid provider request is made unless a separate test explicitly authorizes it.

## Gate 0 — CI / offline tests (zero provider cost)

Run on every pull request:

1. `pnpm install --frozen-lockfile`
2. `pnpm run typecheck`
3. `pnpm --filter @workspace/api-server test`
4. `pnpm --filter @workspace/api-server build`
5. `pytest -q services/ella-gpu-worker/test_worker.py`

Expected: all required steps pass. The live free-image smoke test is informational and may be skipped if its public service is unavailable.

## Gate 1 — Authenticated, no-generation smoke test

Use an owner account in a safe staging environment or a read-only authenticated browser session.

- [ ] Sign in and sign out; confirm owner/admin access is based on server-side identity.
- [ ] Open dashboard and existing projects.
- [ ] Create a draft project without generating media.
- [ ] Edit title, premise, language, visual style and aspect ratio; reload and verify persistence.
- [ ] Create, edit, duplicate and delete a scene; verify only the selected scene changes.
- [ ] Inspect provider list; verify each entry distinguishes configured, tested, connected and currently usable.
- [ ] Inspect job list, timestamps, status, failure details and retry controls.
- [ ] Confirm no job is created just by opening a panel or changing a setting.
- [ ] Verify mobile layout at 390px and 430px widths, including keyboard, safe areas, modals and sticky actions.

## Gate 2 — Cost and privacy safety (mocked providers)

- [ ] Reject image/video/voice generation if explicit charge approval is absent.
- [ ] In zero-spend mode, reject all external paid providers.
- [ ] Permit only explicitly supported local/free paths in zero-spend mode.
- [ ] Require separate privacy consent for anonymous AI Horde prompt/image sharing.
- [ ] Ensure provider errors and logs never expose API keys, authorization headers or encrypted key material.
- [ ] Ensure user A cannot read, modify, queue, retry or export user B's project, scene or job.

## Gate 3 — Story and batch correctness (mocked text/video providers)

Create a deterministic story fixture with at least 6 distinct events, two recurring characters, a repeated prop, a location change and a specific ending.

- [ ] Storyboard events match the source story and preserve chronology.
- [ ] Every scene has a source-event reference or equivalent traceability record.
- [ ] No invented character, prop, event, dialogue or ending.
- [ ] Character IDs refer to the canonical character bible.
- [ ] Each scene receives a unique scene ID and scene-specific prompt.
- [ ] Queue 5, 6 and 10 scenes; each job input must carry its own sceneId and correct prompt.
- [ ] Worker output for scene N must only update scene N.
- [ ] Duplicate submission for an active scene must be rejected/idempotent.
- [ ] Retry must preserve projectId, sceneId, provider/model and source input.
- [ ] Progress must never decrease within one attempt; retry starts a separately identified attempt while preserving total elapsed time.
- [ ] Failure of one scene must not mark unrelated scenes as failed or completed.

## Gate 4 — Worker integration (local test worker first)

Use a local/mock worker with deterministic tiny MP4 output before any real Kaggle GPU session.

- [ ] Register worker and verify authenticated heartbeat.
- [ ] Claim one queued job and confirm it is leased to exactly one worker.
- [ ] Reject wrong/expired worker token.
- [ ] Upload a valid MP4; reject empty, corrupt, oversized and non-video payloads.
- [ ] Verify asset upload succeeds and persisted URL can be read back.
- [ ] Verify callback updates only the matching job and scene.
- [ ] Simulate worker crash, lease expiry and recovery without duplicate final assets.
- [ ] Verify job state and timestamps survive API restart.

## Gate 5 — Storage persistence

- [ ] Confirm all Cloudinary environment variables are present together; partial configuration must fail clearly.
- [ ] Upload image, video and voice fixtures to Cloudinary.
- [ ] Read each asset back and verify content type and bytes.
- [ ] Confirm database stores durable Cloudinary URLs, not temporary local paths.
- [ ] Confirm export can consume Cloudinary assets.
- [ ] Restart/redeploy staging and verify saved assets still load.
- [ ] Verify delete/cleanup behavior and project ownership before deletion.

Do not change production keys or switch storage until the owner explicitly approves the exact change.

## Gate 6 — Export quality

Use deterministic sample video/audio assets.

- [ ] MP4 is readable by ffprobe and contains a video stream.
- [ ] Expected audio stream exists when narration/music is enabled.
- [ ] Total duration matches the timeline within an agreed tolerance.
- [ ] Subtitle start/end times are within the final video duration.
- [ ] Scene order and transitions match the timeline.
- [ ] Aspect ratio and frame rate match export settings.
- [ ] No black gaps, unintended frozen frames or missing scene assets.
- [ ] Export failure leaves the project and source assets intact.

## Gate 7 — Real provider and visual quality (explicit approval required)

Only after the owner approves a named provider/model, number of scenes, resolution and maximum spend:

- [ ] Run one short scene first, not a full batch.
- [ ] Check story action, hands, anatomy, motion, identity, audio and duration.
- [ ] Save source prompt, model/provider, seed and output metadata.
- [ ] Approve multi-scene run only after the single-scene output passes.

## Exit criteria

- All P0 gates pass.
- No unresolved S1/S2 bugs.
- No unapproved paid calls.
- Durable storage verified after restart.
- Real worker output attached to the correct scene.
- Every advertised provider state is truthful.
