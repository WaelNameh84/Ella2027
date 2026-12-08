import test from "node:test";
import assert from "node:assert/strict";

test("Wan2.2 Kaggle worker contract uses one matching engine across API, queue, and notebook", async () => {
  const fs = await import("node:fs/promises");
  const registry = await fs.readFile(new URL("../src/lib/providerRegistry.ts", import.meta.url), "utf8");
  const generation = await fs.readFile(new URL("../src/routes/generation.ts", import.meta.url), "utf8");
  const queue = await fs.readFile(new URL("../src/lib/sceneVideoQueue.ts", import.meta.url), "utf8");
  const workerRoutes = await fs.readFile(new URL("../src/routes/kaggleWorker.ts", import.meta.url), "utf8");
  const notebook = await fs.readFile(new URL("../../../wael2028_v23.py", import.meta.url), "utf8");
  const worker = await fs.readFile(new URL("../../../training/ella_wan22_kaggle_worker.py", import.meta.url), "utf8");

  assert.match(registry, /"local-video-worker"/);
  assert.match(registry, /Wan2\.2 Kaggle T4/);
  assert.match(registry, /KAGGLE_LTX_WORKER_TOKEN/);
  assert.match(generation, /worker: "kaggle-wan22"/);
  assert.match(generation, /kaggle_waiting/);
  assert.match(queue, /worker: "kaggle-wan22"/);
  assert.match(queue, /Wan2\.2 Kaggle worker/);
  assert.match(workerRoutes, /x-ella-worker-engine/);
  assert.match(workerRoutes, /requestedHeader === "wan22" \? "kaggle-wan22" : ""/);
  assert.match(workerRoutes, /input\.worker !== "kaggle-wan22"/);
  assert.match(workerRoutes, /wan22-\$\{jobId\}/);
  assert.doesNotMatch(workerRoutes, /kaggle-ltx|kaggle-animatediff|ltx-\$\{jobId\}/);
  assert.match(worker, /"X-Ella-Worker-Engine": "wan22"/);
  assert.match(worker, /\/kaggle-worker\/claim/);
  assert.match(worker, /referenceImageDataUrl/);
  assert.match(worker, /LoraLoaderModelOnly/);
  assert.match(worker, /WanImageToVideo/);
  assert.match(notebook, /training\/ella_wan22_kaggle_worker\.py/);
});

test("Auto Studio UI orchestrates missing video and voice assets before export", async () => {
  const fs = await import("node:fs/promises");
  const app = await fs.readFile(new URL("../../ai-video-studio/src/App.tsx", import.meta.url), "utf8");
  assert.match(app, /function AutoProductionPanel/);
  assert.match(app, /useQueueSceneVideoGeneration/);
  assert.match(app, /useQueueSceneVoiceGeneration/);
  assert.match(app, /exportMutation\.mutate/);
  assert.match(app, /One-click film production|إنتاج الفيلم بضغطة واحدة/);
});

test("Auto Studio exposes expanded formats, per-scene timing, review gate, and resumable jobs", async () => {
  const fs = await import("node:fs/promises");
  const app = await fs.readFile(new URL("../../ai-video-studio/src/App.tsx", import.meta.url), "utf8");
  assert.match(app, /nursery-rhyme/);
  assert.match(app, /bedtime-story/);
  assert.match(app, /nature-documentary/);
  assert.match(app, /input-quick-scene-duration/);
  assert.match(app, /publicationFormat/);
  assert.match(app, /reviewBeforeRendering/);
  assert.match(app, /Rehydrate the production pipeline/);
  assert.match(app, /scenesNeedingVideo/);
  assert.match(app, /scenesNeedingVoice/);
});

test("Kaggle is the only video execution path; generic direct worker adapter is disabled", async () => {
  const fs = await import("node:fs/promises");
  const media = await fs.readFile(new URL("../src/lib/mediaGeneration.ts", import.meta.url), "utf8");
  const docs = await fs.readFile(new URL("../../../docs/LOCAL_VIDEO_WORKER.md", import.meta.url), "utf8");
  assert.doesNotMatch(media, /LOCAL_VIDEO_WORKER_URL|localVideoWorkerPrediction/);
  assert.match(media, /Wan2\.2 video jobs must be claimed by the Kaggle worker queue/);
  assert.match(docs, /Wan2\.2 Kaggle T4 Worker/);
  assert.match(docs, /training\/ella_wan22_kaggle_worker\.py/);
});

test("one-click storyboard generation queues scenes for the Wan2.2 Kaggle worker", async () => {
  const fs = await import("node:fs/promises");
  const app = await fs.readFile(new URL("../../ai-video-studio/src/App.tsx", import.meta.url), "utf8");
  const jobs = await fs.readFile(new URL("../src/lib/studioJobs.ts", import.meta.url), "utf8");
  const queue = await fs.readFile(new URL("../src/lib/sceneVideoQueue.ts", import.meta.url), "utf8");
  const workerRoutes = await fs.readFile(new URL("../src/routes/kaggleWorker.ts", import.meta.url), "utf8");
  const worker = await fs.readFile(new URL("../../../training/ella_wan22_kaggle_worker.py", import.meta.url), "utf8");

  assert.match(app, /setAutoGenerateVideo\(true\)/);
  assert.match(app, /readyLocalVideoWorker/);
  assert.match(app, /allowExternalProviders === true \|\| readyLocalVideoWorker/);
  assert.match(app, /settingsQuery\.data\?\.freeMode \? localVideoKey/);
  assert.match(app, /توليد المشاهد وإرسال كل المقاطع إلى المهام/);
  assert.match(jobs, /if \(input\.autoGenerateVideo === true\)/);
  assert.match(jobs, /for \(const scene of orderedScenes\)/);
  assert.match(jobs, /queuedVideoJobs !== orderedScenes\.length/);
  assert.match(queue, /kaggle-wan22/);
  assert.match(workerRoutes, /kaggle-wan22/);
  assert.match(worker, /while True:/);
  assert.match(worker, /process_job\(job, comfy_proc\)/);
});
