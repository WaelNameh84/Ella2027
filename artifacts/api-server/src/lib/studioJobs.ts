import { and, asc, eq, notInArray } from "drizzle-orm";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import {
  db,
  projectsTable,
  providerKeysTable,
  providerSettingsTable,
  scenesTable,
  studioJobsTable,
} from "@workspace/db";
import type { SceneAssetVersion, StudioCharacter } from "@workspace/db";
import { logger } from "./logger";
import { buildDirectorContinuityRules, auditSceneContinuity } from "./autonomousStudio";
import { decryptProviderKey } from "./secretVault";
import {
  classifyProviderResponse,
  generateWithProvider,
  providerCredentialUsable,
  type ProviderStatus,
} from "./providerRegistry";
import { renderMp4 } from "./videoExport";
import { convertImageToWebp, downloadPublicHttps, generateNarration, generateStill, generateVideo, isProviderCallError, trimGeneratedVideo } from "./mediaGeneration";
import { isCloudinaryStorageEnabled, readGeneratedAsset, saveGeneratedAsset, validateUploadedImage } from "./studioAssets";
import { isZeroSpendMode, ZERO_SPEND_ERROR } from "./spendingGuard";
import { createTestImage, createTestWav } from "./freeTestProvider";
import { generatePiperNarration, PIPER_LOCAL_PROVIDER_KEY } from "./piperTts";
import { AI_HORDE_PROVIDER_KEY, describeAiHordeStatus, listAiHordeModels, submitAiHordeImage, waitForAiHordeImage } from "./aiHorde";
import { buildSceneVideoQueue } from "./sceneVideoQueue";

type SceneDraft = {
  title: string;
  description: string;
  imagePrompt: string;
  narration: string;
  durationSeconds: number;
  shotType: string;
  cameraMovement: string;
  location: string;
  lighting: string;
  characterIds: string[];
};

export const FREE_TEST_PROVIDER_KEY = "00000000-0000-4000-8000-000000000000";

type ScriptResult = { scenes: SceneDraft[]; characters: StudioCharacter[]; production?: { videoType?: string; aspectRatio?: string; visualStyle?: string; targetDurationSeconds?: number } };

type JobInput = {
  providerKeyId?: string | null;
  allowRotation?: boolean;
  approvePotentialCharges?: boolean;
  acceptAiHordePrivacy?: boolean;
  resolution?: number;
  fps?: number;
  includeSubtitles?: boolean;
  format?: "mp4" | "webm";
  codec?: "h264" | "hevc";
  subtitleStyle?: "classic" | "outline" | "pill";
  sceneId?: string;
  model?: string;
  mode?: "text" | "image";
  outputs?: number;
  seed?: number | null;
  negativePrompt?: string | null;
  voiceId?: string;
  sceneCount?: number;
  sceneDurationSeconds?: number;
  sceneStyle?: string;
  autoScenePlan?: boolean;
  autoProductionSettings?: boolean;
  story?: string;
  autoGenerateVideo?: boolean;
  videoProviderKeyId?: string | null;
  videoModel?: string;
  approveVideoCharges?: boolean;
};

function parseGeneratedJson(text: string): ScriptResult {
  const normalized = text.replace(/```(?:json)?/gi, "").trim();
  const firstBrace = normalized.indexOf("{");
  const lastBrace = normalized.lastIndexOf("}");
  if (firstBrace < 0 || lastBrace <= firstBrace) {
    throw new Error("The provider did not return a valid storyboard.");
  }
  let data: unknown;
  try {
    data = JSON.parse(normalized.slice(firstBrace, lastBrace + 1));
  } catch {
    throw new Error("The provider response was not valid JSON.");
  }
  const response = data as { scenes?: unknown; characters?: unknown; production?: unknown };
  const scenes = response.scenes;
  if (!Array.isArray(scenes) || scenes.length < 1 || scenes.length > 24) {
    throw new Error("The provider returned an invalid number of scenes.");
  }
  const characters: StudioCharacter[] = Array.isArray(response.characters)
    ? response.characters.slice(0, 24).map((character, index) => {
      const item = character as Record<string, unknown>;
      const value = (field: string, fallback = "") =>
        typeof item[field] === "string" ? (item[field] as string).trim() : fallback;
      return {
        id: value("id", `character-${index + 1}`).slice(0, 100),
        name: value("name", `Character ${index + 1}`).slice(0, 160),
        description: value("description").slice(0, 4000),
        costume: value("costume").slice(0, 2000),
        voiceDescription: value("voiceDescription").slice(0, 1000),
        referenceImageUrl: null,
      };
    }).filter((character) => character.name)
    : [];
  const rawProduction = response.production && typeof response.production === "object" ? response.production as Record<string, unknown> : {};
  const allowedRatios = ["16:9", "9:16", "1:1", "4:5", "4:3", "3:2"];
  const production = {
    videoType: typeof rawProduction.videoType === "string" ? rawProduction.videoType.slice(0, 120) : undefined,
    aspectRatio: typeof rawProduction.aspectRatio === "string" && allowedRatios.includes(rawProduction.aspectRatio) ? rawProduction.aspectRatio : undefined,
    visualStyle: typeof rawProduction.visualStyle === "string" ? rawProduction.visualStyle.slice(0, 200) : undefined,
    targetDurationSeconds: Number.isFinite(Number(rawProduction.targetDurationSeconds)) ? Math.max(5, Math.min(3600, Math.round(Number(rawProduction.targetDurationSeconds)))) : undefined,
  };
  return {
    characters,
    production,
    scenes: scenes.map((scene, index) => {
    const item = scene as Record<string, unknown>;
    const title = typeof item.title === "string" ? item.title.trim() : "";
    const description = typeof item.description === "string" ? item.description.trim() : "";
    const imagePrompt = typeof item.imagePrompt === "string" ? item.imagePrompt.trim() : "";
    const narration = typeof item.narration === "string" ? item.narration.trim() : "";
    const duration = Number(item.durationSeconds);
    if (!title || !description || !imagePrompt || !Number.isFinite(duration)) {
      throw new Error(`Generated scene ${index + 1} is incomplete.`);
    }
    return {
      title: title.slice(0, 160),
      description: description.slice(0, 6000),
      imagePrompt: imagePrompt.slice(0, 6000),
      narration: narration.slice(0, 6000),
      durationSeconds: Math.min(600, Math.max(1, Math.round(duration))),
      shotType: typeof item.shotType === "string" ? item.shotType.slice(0, 100) : "wide",
      cameraMovement: typeof item.cameraMovement === "string" ? item.cameraMovement.slice(0, 100) : "static",
      location: typeof item.location === "string" ? item.location.slice(0, 2000) : "",
      lighting: typeof item.lighting === "string" ? item.lighting.slice(0, 2000) : "",
      characterIds: Array.isArray(item.characterIds)
        ? item.characterIds.filter((value): value is string => typeof value === "string").slice(0, 24)
        : [],
    };
    }),
  };
}

function safeJobError(error: unknown): string {
  if (error instanceof Error) {
    return error.message.slice(0, 1000);
  }
  return "The job could not be completed.";
}

function supportsJob(provider: string, jobType: JobKind): boolean {
  if (jobType === "image") return ["openai", "stability", "replicate", "huggingface"].includes(provider);
  if (jobType === "video") return ["replicate", "fal", "agnes", "magic-hour", "local-video-worker", "ella-kaggle-studio"].includes(provider);
  if (jobType === "voice") return ["elevenlabs", "openai", "openai-audio", "google-tts", "azure-speech", "piper-local"].includes(provider);
  return false;
}

type JobKind = "image" | "video" | "voice";

function orderedWithFallback<T extends { provider: string }>(rows: T[], fallbackProvider: string | null) {
  if (!fallbackProvider) return rows;
  return [
    ...rows.filter((row) => row.provider !== fallbackProvider),
    ...rows.filter((row) => row.provider === fallbackProvider),
  ];
}

function orderedWithSelected<T extends { id: string; provider: string }>(
  rows: T[],
  selected: T,
  fallbackProvider: string | null,
) {
  return [
    selected,
    ...rows.filter((row) => row.id !== selected.id && row.provider === selected.provider),
    ...rows.filter((row) => row.provider !== selected.provider && row.provider === fallbackProvider),
    ...rows.filter((row) => row.id !== selected.id && row.provider !== selected.provider && row.provider !== fallbackProvider),
  ];
}

function selectedCanFailOver(
  row: { status: string; cooldownUntil: Date | null },
  settings: Awaited<ReturnType<typeof providerSettingsFor>> | undefined,
  now: number,
) {
  if (row.status === "invalid") return true;
  if (!row.cooldownUntil || row.cooldownUntil.getTime() <= now) return false;
  if (row.status === "rate_limited") return Boolean(settings?.rotateOnRateLimit);
  if (row.status === "quota_limited") return Boolean(settings?.rotateOnQuota);
  return false;
}

async function providerSettingsFor(userId: string) {
  await db.insert(providerSettingsTable)
    .values({ userId })
    .onConflictDoNothing({ target: providerSettingsTable.userId });
  const [settings] = await db.select().from(providerSettingsTable)
    .where(eq(providerSettingsTable.userId, userId))
    .limit(1);
  return settings;
}

async function callMediaProvider<T>(
  job: typeof studioJobsTable.$inferSelect,
  serviceType: "image" | "video" | "voice",
  selectedKeyId: string | null | undefined,
  stage: string,
  call: (provider: string, key: string) => Promise<T>,
): Promise<T> {
  const settings = await providerSettingsFor(job.userId);
  const eligible = await db.select().from(providerKeysTable).where(and(
    eq(providerKeysTable.userId, job.userId),
    eq(providerKeysTable.serviceType, serviceType),
    eq(providerKeysTable.enabled, true),
  )).orderBy(asc(providerKeysTable.priority), asc(providerKeysTable.createdAt));
  const now = Date.now();
  const candidates = eligible.filter((row) =>
    supportsJob(row.provider, job.jobType as JobKind)
    && providerCredentialUsable(row.provider, row.status as ProviderStatus)
    && (!row.cooldownUntil || row.cooldownUntil.getTime() <= now),
  );
  const fallbackProvider = settings?.fallbackProvider?.trim() || null;
  let ordered = orderedWithFallback(candidates, fallbackProvider);
  if (selectedKeyId) {
    const requested = eligible.find((row) => row.id === selectedKeyId);
    if (!requested || !supportsJob(requested.provider, job.jobType as JobKind)) {
      throw new Error("The selected provider key is disabled or incompatible.");
    }
    const selected = candidates.find((row) => row.id === selectedKeyId);
    if (selected) ordered = orderedWithSelected(candidates, selected, fallbackProvider);
    else if (settings?.autoRotate && selectedCanFailOver(requested, settings, now)) {
      ordered = orderedWithFallback(candidates, fallbackProvider);
    } else {
      throw new Error("The selected provider key is cooling down; automatic failover is disabled for this limit.");
    }
  }
  if (!settings?.autoRotate) ordered = ordered.slice(0, 1);
  const maxAttempts = Math.max(1, Math.min(settings?.maxAttempts ?? 3, ordered.length));
  if (!ordered.length) throw new Error(`No usable ${serviceType} provider key is configured.`);
  let lastMessage = "All configured providers failed.";
  for (const [attempt, row] of ordered.slice(0, maxAttempts).entries()) {
    await updateJob(job.id, {
      stage,
      progress: Math.min(30 + attempt * 10, 75),
      message: `Trying ${row.provider} (${attempt + 1}/${Math.min(maxAttempts, ordered.length)}).`,
    });
    try {
      const result = await call(row.provider, decryptProviderKey(row.encryptedKey));
      await db.update(providerKeysTable).set({
        status: "valid",
        usedCount: row.usedCount + 1,
        cooldownUntil: null,
        testMessage: `Last ${serviceType} request succeeded.`,
      }).where(eq(providerKeysTable.id, row.id));
      return result;
    } catch (error) {
      const classification = isProviderCallError(error)
        ? classifyProviderResponse(error.providerStatus, error.responseBody)
        : { status: "unavailable" as const, message: safeJobError(error) };
      lastMessage = classification.message;
      const cooldownUntil = ["rate_limited", "quota_limited"].includes(classification.status)
        ? new Date(Date.now() + Math.max(60, settings?.retryDelaySeconds ?? 60) * 1000)
        : null;
      // A completed Gradio generation can still fail while downloading or
      // saving its output. That is a job/result failure, not proof that the
      // shared worker credential became invalid. Keep this provider key valid
      // so the user is not forced into a retest/retry loop after every clip.
      const preserveEllaCredential = row.provider === "ella-kaggle-studio"
        && classification.status === "unavailable";
      await db.update(providerKeysTable).set({
        ...(!preserveEllaCredential ? { status: classification.status } : {}),
        testMessage: preserveEllaCredential
          ? `Credential remains valid; generation/result step failed: ${classification.message}`
          : classification.message,
        cooldownUntil,
      }).where(eq(providerKeysTable.id, row.id));
      const canRotate = classification.status === "invalid"
        ? true
        : classification.status === "rate_limited"
        ? settings?.rotateOnRateLimit
        : classification.status === "quota_limited"
          ? settings?.rotateOnQuota
          : settings?.rotateOnConnectionFailure;
      if (!canRotate || !settings?.autoRotate) break;
      const delay = Math.min(settings.retryDelaySeconds, 10);
      if (delay > 0) await new Promise((resolvePromise) => setTimeout(resolvePromise, delay * 1000));
    }
  }
  throw new Error(lastMessage);
}

async function claimNextJob() {
  return db.transaction(async (tx) => {
    const [candidate] = await tx
      .select()
      .from(studioJobsTable)
      .where(and(eq(studioJobsTable.status, "queued"), notInArray(studioJobsTable.stage, ["kaggle_waiting", "kaggle_generating"])))
      .orderBy(asc(studioJobsTable.createdAt))
      .limit(1)
      .for("update", { skipLocked: true });
    if (!candidate) return null;

    const [claimed] = await tx
      .update(studioJobsTable)
      .set({
        status: "running",
        stage: candidate.stage === "queued" ? "starting" : candidate.stage,
        message: "Processing has started.",
        attempts: candidate.attempts + 1,
        startedAt: candidate.startedAt ?? new Date(),
        updatedAt: new Date(),
      })
      .where(and(
        eq(studioJobsTable.id, candidate.id),
        eq(studioJobsTable.status, "queued"),
      ))
      .returning();
    return claimed ?? null;
  });
}

async function updateJob(
  jobId: string,
  updates: Partial<typeof studioJobsTable.$inferInsert>,
): Promise<void> {
  await db.update(studioJobsTable)
    .set({ ...updates, updatedAt: new Date() })
    .where(eq(studioJobsTable.id, jobId));
}

function getExplicitQuickConstraints(story: string): { sceneCount?: number; durationSeconds?: number } {
  const value = story.toLowerCase().replace(/[٠-٩]/g, (digit) => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)));
  const sceneCount = /(?:مشهد\s+(?:واحد|واحدة)|one\s+scene|single\s+scene|only\s+one\s+scene)/i.test(value) ? 1 : undefined;
  const numeric = value.match(/(\d{1,3})\s*(?:ثانية|ثواني|ث|seconds?|secs?)/i);
  const wordFive = /(?:خمس|خمسة)\s*(?:ثواني|ثانية)/i.test(value) || /five\s+seconds?/i.test(value);
  const duration = numeric ? Number(numeric[1]) : wordFive ? 5 : undefined;
  return { ...(sceneCount ? { sceneCount } : {}), ...(duration && duration >= 1 && duration <= 600 ? { durationSeconds: duration } : {}) };
}
async function processScriptJob(job: typeof studioJobsTable.$inferSelect): Promise<void> {
  const input = job.input as JobInput;
  if (input.approvePotentialCharges !== true) {
    throw new Error("Confirm possible provider charges before retrying this job.");
  }
  const [project] = await db.select().from(projectsTable)
    .where(and(eq(projectsTable.id, job.projectId), eq(projectsTable.userId, job.userId)))
    .limit(1);
  if (!project) throw new Error("The project for this job no longer exists.");

  let generated: ScriptResult | undefined;
  const savedScenes = job.result?.scenes;
  if (Array.isArray(savedScenes)) {
    generated = {
      scenes: savedScenes as SceneDraft[],
      characters: Array.isArray(job.result?.characters)
        ? job.result.characters as StudioCharacter[]
        : project.characters ?? [],
      production: job.result?.production && typeof job.result.production === "object" ? job.result.production as ScriptResult["production"] : undefined,
    };
  } else {
    const currentScenes = await db.select({ id: scenesTable.id })
      .from(scenesTable)
      .where(and(
        eq(scenesTable.projectId, project.id),
        eq(scenesTable.userId, job.userId),
      ));
    if (currentScenes.length) {
      throw new Error("This project already has scenes. Remove them before generating a new storyboard.");
    }

    const [settings] = await db
      .insert(providerSettingsTable)
      .values({ userId: job.userId })
      .onConflictDoNothing({ target: providerSettingsTable.userId })
      .returning();
    const userSettings = settings ?? (await db.select().from(providerSettingsTable)
      .where(eq(providerSettingsTable.userId, job.userId)).limit(1))[0];
    const eligible = await db.select().from(providerKeysTable).where(and(
      eq(providerKeysTable.userId, job.userId),
      eq(providerKeysTable.serviceType, "text"),
      eq(providerKeysTable.enabled, true),
    )).orderBy(asc(providerKeysTable.priority), asc(providerKeysTable.createdAt));
    const now = Date.now();
    const candidates = eligible.filter((key) =>
      providerCredentialUsable(key.provider, key.status as ProviderStatus)
      && (!key.cooldownUntil || key.cooldownUntil.getTime() <= now),
    );
    const fallbackProvider = userSettings?.fallbackProvider?.trim() || null;
    const rotate = input.allowRotation !== false && userSettings?.autoRotate !== false;
    let ordered = orderedWithFallback(candidates, fallbackProvider);
    if (input.providerKeyId) {
      const requested = eligible.find((key) => key.id === input.providerKeyId);
      if (!requested) throw new Error("The selected text key is disabled or unavailable.");
      const selected = candidates.find((key) => key.id === input.providerKeyId);
      if (selected) ordered = orderedWithSelected(candidates, selected, fallbackProvider);
      else if (rotate && selectedCanFailOver(requested, userSettings, now)) {
        ordered = orderedWithFallback(candidates, fallbackProvider);
      } else {
        throw new Error("The selected text key is cooling down; automatic failover is disabled for this limit.");
      }
    }
    if (!rotate) ordered = ordered.slice(0, 1);
    if (!ordered.length) throw new Error("No usable text provider is configured. Add and test a provider key.");

    const explicitQuickConstraints = input.autoScenePlan ? getExplicitQuickConstraints(input.story?.trim() || project.idea) : {};
    const prompt = [
      "Analyze the premise and create a production-ready film script, character bible, and storyboard. Return only valid JSON with this shape:",
      buildDirectorContinuityRules(),
      '{"production":{"videoType":"...","aspectRatio":"9:16","visualStyle":"...","targetDurationSeconds":30},"characters":[{"id":"character-1","name":"...","description":"fixed visual identity","costume":"fixed costume","voiceDescription":"..."}],"scenes":[{"title":"...","description":"...","imagePrompt":"...","narration":"...","durationSeconds":8,"shotType":"wide","cameraMovement":"slow push-in","location":"...","lighting":"...","characterIds":["character-1"]}]}',
      `Concept: ${input.story?.trim() || project.idea}`,
      input.autoProductionSettings
        ? "AI PRODUCTION DECISION: Choose the best video type, aspect ratio (16:9, 9:16, 1:1, 4:5, 4:3 or 3:2), visual style and total runtime for the concept and likely publishing platform. Return these choices in the top-level production object. Respect explicit format or duration constraints written by the user in the Concept; otherwise decide intelligently."
        : `Video type: ${project.videoType}`,
      `Language: ${project.language}`,
      `Audience: ${project.audience}`,
      input.autoProductionSettings ? "Choose a visual style that serves the concept and include it in production.visualStyle." : `Visual style: ${project.visualStyle}`,
      input.autoScenePlan
        ? "AI SCENE PLAN: Choose 1–24 scenes from the story beats. Respect any explicit scene count and per-scene duration stated in the Concept exactly; never override them. If the user gives no exact count or duration, choose suitable values automatically. Preserve all important events and the ending."
        : `Requested scene count: exactly ${input.sceneCount ?? 6} scenes`,
      input.autoScenePlan
        ? `Target total duration: ${explicitQuickConstraints.sceneCount && explicitQuickConstraints.durationSeconds ? explicitQuickConstraints.sceneCount * explicitQuickConstraints.durationSeconds : project.durationSeconds} seconds; respect explicit user duration constraints.`
        : `Exact duration for every scene: ${input.sceneDurationSeconds ?? 8} seconds`,
      `Scene direction: ${input.sceneStyle ?? (project.visualStyle || "Cinematic")}`,
      input.autoProductionSettings ? "Do not assume a preset total duration; choose the target runtime and set production.targetDurationSeconds to the sum of the scene durations." : `Target duration: ${project.durationSeconds} seconds`,
      input.autoScenePlan
        ? explicitQuickConstraints.sceneCount || explicitQuickConstraints.durationSeconds ? "Return exactly the explicit scene count and exact duration requested by the user. These constraints override automatic planning." : "Do not force equal-length scenes. Return 1–24 scenes, each with a durationSeconds value appropriate to its narrative beat."
        : `Return exactly ${input.sceneCount ?? 6} scenes. Set durationSeconds to exactly ${input.sceneDurationSeconds ?? 8} for every scene.`,
      "CHARACTER IDENTITY LOCK: Build a reusable character bible with one stable ID per person and highly specific immutable visual identity: apparent age, face shape, eye shape/color, skin tone, nose, hairline/style/color, body proportions, distinguishing marks, fixed base costume, footwear, accessories, and exact color palette. Define a stable voice identity (language, accent, pitch, timbre, speaking rhythm). Reuse the exact same identity and costume in every scene unless the story explicitly changes clothing. Assign only valid characterIds to each scene. For every scene imagePrompt, repeat the assigned character's exact visual identity and costume in a dedicated CHARACTER LOCK sentence; do not use vague phrases such as 'same person'. Expressions, pose, camera angle and lighting may change; facial identity and defining traits must not. Keep props, injuries, wetness, dirt, costume damage, geography and timeline continuous. Every scene must contain shot type, camera movement, location, lighting, action, speaker-labelled dialogue/narration, and sound design notes. Internally plan short visual beats so the video worker can split long scenes without losing continuity.",
      "CRITICAL SCENE UNIQUENESS: Every requested scene must depict a different next event in the story. Never copy or paraphrase another scene's description or imagePrompt. Give every scene its own distinct physical action, composition, camera framing or movement, and visual beat while preserving character identity and chronological continuity. Scene 1 must not be repeated in scenes 2 onward. The imagePrompt must describe only that scene, not a generic film-wide prompt.",
      "SOURCE-STORY LOCK (HIGHEST PRIORITY): The user's story is authoritative. First extract its explicit characters, relationships, locations, objects, events, order, and ending as a private story-fact ledger. Build scenes only from those facts and the minimum physical transitions needed to depict them. Do not replace, omit, reorder, reinterpret, summarize away, or contradict any named event, relationship, object, location, or ending. Do not invent new plot events, characters, props, motivations, dialogue, discoveries, or outcomes. Every scene must map to a specific source-story event; if a detail is not in the story and is not physically necessary, leave it out. If the story is short, keep the video short and faithful instead of padding it with unrelated action.",
      "STORY-FIRST VISUAL STORYTELLING (MANDATORY): Treat the Concept as a chronological chain of concrete events. Each scene must depict the next required event and show its cause-and-effect. Start each scene description and imagePrompt with the exact story action, not atmosphere. Show a named object only when the story requires it. Do not substitute generic scenery, unrelated gestures, decorative shots, or repeated poses for plot events. Change location only when the source story changes location. The final scene must depict the actual stated ending, not an invented resolution. Character identity remains consistent while pose and action change only as the story requires.",
      input.story?.trim()
        ? input.autoScenePlan
          ? "Treat the Concept as the complete source story. Preserve every important event, chronological order, tone, character relationship and the original ending. Split it into a natural number of scenes based on meaningful changes of action, place, time or dramatic beat; do not impose an equal or preset scene count. Choose a duration for each scene that fits its action."
          : "Treat the Concept as the complete source story. Preserve the main events, order, tone, characters, relationships, and ending. Divide it into exactly the requested number of scenes without changing the plot."
        : "Create 1 to 8 recurring character profiles and refer to them by stable IDs. Keep each character's face, age, hair, body, costume, palette, voice and defining features identical across every scene. Make every image prompt repeat the relevant character's full fixed identity, plus scene-specific action, shot size, camera movement, lens feel, location, lighting and composition. Write dialogue and narration in the selected language.",
      "PROFESSIONAL LIVE-ACTION REALISM (MANDATORY): Unless the user explicitly requests animation, illustration, anime, fantasy art, or another stylized medium, default to photorealistic live-action cinema. Specify physically plausible human anatomy, natural skin texture, realistic eyes and hands, coherent lighting, believable materials, natural motion blur, grounded shadows, and real-world camera optics. Avoid plastic skin, wax figures, painterly rendering, videogame CGI, surreal anatomy, artificial facial features, and dreamlike imagery.",
      "ACTION CHOREOGRAPHY (MANDATORY): Translate each story beat into exactly one primary, observable action. Specify the starting pose, the single intended movement, the object or person involved, the contact point, direction, and final pose. Never add filler gestures, fidgeting, waving, pointing, hand flourishes, extra reactions, walking, or secondary actions unless the source story explicitly requires them. For children and other non-speaking subjects, default to calm natural posture; hands remain relaxed and still unless the described action requires hand use. Do not invent actions to make a clip look busier. Preserve the exact story event and its cause-and-effect. No duplicated limbs, extra fingers, ghosting, double exposure, flicker, sliding feet, rubbery motion, or impossible body mechanics.",
      "SHORT-PROMPT EXPANSION: When the user's concept is brief, creatively infer only the minimum connective actions needed to make a coherent beginning, middle, and ending. Do not omit any named subject, object, location, discovery, or requested outcome. Allocate scenes according to meaningful story beats and available runtime; do not spend the whole video on one character or one location when the concept requires multiple events.",
      "REALISM AND STORY FIDELITY OVERRIDE DECORATION: Prefer clear readable action and plot fidelity over elaborate atmosphere, unnecessary camera movement, extra characters, random gestures, spectacle, or decorative shots. Keep camera movement restrained and motivated. Each scene must visibly depict its own stated event; never claim an event is shown if the imagePrompt does not depict it.",
      "If a story contains several characters, never merge them or change their names. Character descriptions must be concrete enough to recreate the same person in a separate generation. Do not put conflicting wardrobe or facial details in different scenes.",
    ].join("\n");

    let lastError = "All configured providers failed.";
    for (const keyRow of ordered.slice(0, userSettings?.maxAttempts ?? 3)) {
      await updateJob(job.id, {
        stage: "provider_request",
        progress: 20,
        message: `Generating the storyboard with ${keyRow.provider}.`,
      });
      let key: string;
      try {
        key = decryptProviderKey(keyRow.encryptedKey);
      } catch {
        throw new Error("A saved provider key cannot be decrypted. Check the server encryption secret.");
      }
      try {
        const response = await generateWithProvider(keyRow.provider, key, prompt);
        const parsedResponse = parseGeneratedJson(response);
        const characterById = new Map(parsedResponse.characters.map((character) => [character.id, character]));
        const parsed: ScriptResult = {
          ...parsedResponse,
          scenes: parsedResponse.scenes.map((scene) => {
            const assigned = scene.characterIds.filter((id) => characterById.has(id));
            const locks = assigned.map((id) => {
              const character = characterById.get(id)!;
              return `LOCKED CHARACTER ${character.id} — ${character.name}: ${character.description} Fixed costume: ${character.costume}. Preserve this exact face, hair, age, body proportions and color palette; only pose, expression and camera angle may change.`;
            });
            return {
              ...scene,
              characterIds: assigned,
              imagePrompt: [scene.imagePrompt, ...locks].join("\\n"),
            };
          }),
        };
        const continuity = auditSceneContinuity(
          parsed.scenes.map((scene, index) => ({
            sceneId: `scene-${index + 1}`,
            characterIds: scene.characterIds,
            location: scene.location,
            lighting: scene.lighting,
            description: scene.description,
          })),
          parsed.characters.map((character) => character.id),
        );
        const blockingContinuity = continuity.filter((issue) => issue.severity === "error");
        if (blockingContinuity.length) {
          throw new Error(`Storyboard continuity check failed: ${blockingContinuity[0].message}`);
        }
        const expectedSceneCount = input.sceneCount ?? 6;
        if (!input.autoScenePlan && parsed.scenes.length !== expectedSceneCount) {
          throw new Error(`Generated scene count mismatch: expected ${expectedSceneCount}, received ${parsed.scenes.length}.`);
        }
        generated = {
          ...parsed,
          scenes: (input.autoScenePlan && explicitQuickConstraints.sceneCount ? parsed.scenes.slice(0, explicitQuickConstraints.sceneCount) : parsed.scenes).map((scene) => ({
            ...scene,
            durationSeconds: input.autoScenePlan ? explicitQuickConstraints.durationSeconds ?? scene.durationSeconds : input.sceneDurationSeconds ?? 8,
          })),
        };
        await db.transaction(async (tx) => {
          await tx.update(providerKeysTable).set({
            status: "valid",
            usedCount: keyRow.usedCount + 1,
            cooldownUntil: null,
            testMessage: "Last storyboard request succeeded.",
          }).where(eq(providerKeysTable.id, keyRow.id));
          await tx.update(studioJobsTable).set({
            stage: "storyboard_ready",
            progress: 60,
            message: "Storyboard saved. Preparing scenes.",
            result: generated,
            updatedAt: new Date(),
          }).where(eq(studioJobsTable.id, job.id));
        });
        break;
      } catch (error) {
        const details = error as Error & { providerStatus?: number; responseBody?: string };
        const errorMessage = error instanceof Error ? error.message : "";
        const invalidStoryboard = !details.providerStatus && (
          errorMessage.includes("valid storyboard")
          || errorMessage.includes("valid JSON")
          || errorMessage.startsWith("Generated scene")
        );
        if (invalidStoryboard) {
          lastError = errorMessage;
          await db.update(providerKeysTable).set({
            status: "valid",
            usedCount: keyRow.usedCount + 1,
            testMessage: "The provider responded, but its storyboard format was invalid.",
          }).where(eq(providerKeysTable.id, keyRow.id));
          if (!rotate) break;
          continue;
        }
        const classification = details.providerStatus
          ? classifyProviderResponse(details.providerStatus, details.responseBody ?? "")
          : { status: "unavailable" as const, message: "The provider could not be reached." };
        lastError = classification.status === "quota_limited"
          ? `Quota/billing limit from ${keyRow.provider}: the provider reports no available quota or credits. This is a provider-account limit, not proof that the key is malformed. Check that provider's usage/quota page, wait for its free quota reset, or use another provider with available quota. The app did not purchase credits or upgrade the account.`
          : details.providerStatus
            ? `${keyRow.provider}: ${classification.message}`
            : classification.message;
        if (details.providerStatus === 400) {
          await db.update(providerKeysTable).set({
            testMessage: `${keyRow.provider}: ${classification.message}`,
          }).where(eq(providerKeysTable.id, keyRow.id));
          const canRotate = userSettings?.rotateOnConnectionFailure;
          if (!canRotate || !rotate) break;
          const delay = Math.min(userSettings?.retryDelaySeconds ?? 0, 10);
          if (delay > 0) await new Promise((resolvePromise) => setTimeout(resolvePromise, delay * 1000));
          continue;
        }
        await db.update(providerKeysTable).set({
          status: classification.status,
          testMessage: classification.message,
          cooldownUntil: ["rate_limited", "quota_limited"].includes(classification.status)
            ? new Date(Date.now() + Math.max(60, userSettings?.retryDelaySeconds ?? 60) * 1000)
            : null,
        }).where(eq(providerKeysTable.id, keyRow.id));
        const canRotate = classification.status === "invalid"
          ? true
          : classification.status === "rate_limited"
          ? userSettings?.rotateOnRateLimit
          : classification.status === "quota_limited"
            ? userSettings?.rotateOnQuota
            : userSettings?.rotateOnConnectionFailure;
        if (!canRotate || !rotate) break;
        const delay = Math.min(userSettings?.retryDelaySeconds ?? 0, 10);
        if (delay > 0) await new Promise((resolvePromise) => setTimeout(resolvePromise, delay * 1000));
      }
    }
    if (!generated) throw new Error(lastError);
  }

  await updateJob(job.id, {
    stage: "saving_scenes",
    progress: 75,
    message: "Saving storyboard scenes.",
  });
  await db.transaction(async (tx) => {
    const existing = await tx.select({ id: scenesTable.id })
      .from(scenesTable)
      .where(and(
        eq(scenesTable.projectId, project.id),
        eq(scenesTable.userId, job.userId),
      ));
    if (existing.length) {
      throw new Error("The project changed while this job was running. Review its existing scenes.");
    }
    const insertedScenes = await tx.insert(scenesTable).values(generated!.scenes.map((scene, index) => ({
      projectId: project.id,
      userId: job.userId,
      sortOrder: index,
      ...scene,
    }))).returning();

    if (input.autoGenerateVideo === true) {
      const [videoKey] = await tx.select().from(providerKeysTable).where(and(
        eq(providerKeysTable.id, String(input.videoProviderKeyId ?? "")),
        eq(providerKeysTable.userId, job.userId),
        eq(providerKeysTable.serviceType, "video"),
        eq(providerKeysTable.enabled, true),
      )).limit(1);
      if (!videoKey || !supportsJob(videoKey.provider, "video")
        || !providerCredentialUsable(videoKey.provider, videoKey.status as ProviderStatus)
        || (videoKey.cooldownUntil && videoKey.cooldownUntil.getTime() > Date.now())
        || input.approveVideoCharges !== true || !input.videoModel?.trim()) {
        throw new Error("Automatic video generation could not be queued because the selected video provider is no longer ready or approved.");
      }
      const localWorker = videoKey.provider === "local-video-worker";
      const queuePlan = buildSceneVideoQueue(insertedScenes, {
        providerKeyId: videoKey.id,
        model: input.videoModel!.trim(),
        localWorker,
      });
      let queuedVideoJobs = 0;
      const queueTime = Date.now();
      for (const entry of queuePlan) {
        const [queuedJob] = await tx.insert(studioJobsTable).values({
          userId: job.userId,
          projectId: project.id,
          jobType: "video",
          stage: entry.stage,
          input: entry.input,
          message: entry.message,
          createdAt: new Date(queueTime + entry.offsetMs),
          updatedAt: new Date(queueTime + entry.offsetMs),
        }).returning({ id: studioJobsTable.id });
        if (!queuedJob?.id) {
          throw new Error(`Could not queue video generation for scene ${entry.sceneId}.`);
        }
        queuedVideoJobs += 1;
      }
      if (queuedVideoJobs !== queuePlan.length) {
        throw new Error(`Only ${queuedVideoJobs} of ${queuePlan.length} scene videos were queued.`);
      }
      console.info(`[studio] Queued ${queuedVideoJobs} video jobs for ${queuePlan.length} storyboard scenes in order.`);
    }

    const actualDuration = generated!.scenes.reduce((total, scene) => total + scene.durationSeconds, 0);
    await tx.update(projectsTable).set({
      status: "editing",
      progress: 45,
      durationSeconds: Math.max(5, Math.min(3600, actualDuration)),
      ...(input.autoProductionSettings ? {
        ...(generated!.production?.videoType ? { videoType: generated!.production.videoType } : {}),
        ...(generated!.production?.aspectRatio ? { aspectRatio: generated!.production.aspectRatio } : {}),
        ...(generated!.production?.visualStyle ? { visualStyle: generated!.production.visualStyle } : {}),
      } : {}),
      characters: generated!.characters,
    })
      .where(and(eq(projectsTable.id, project.id), eq(projectsTable.userId, job.userId)));
    await tx.update(studioJobsTable).set({
      status: "completed",
      stage: "completed",
      progress: 100,
      message: "Storyboard generated and saved.",
      error: null,
      completedAt: new Date(),
      updatedAt: new Date(),
    }).where(eq(studioJobsTable.id, job.id));
  });
}

async function assignedCharacterReferenceImages(
  project: typeof projectsTable.$inferSelect,
  scene: typeof scenesTable.$inferSelect,
  userId: string,
): Promise<Buffer[]> {
  const sceneCharacterIds = Array.isArray(scene.characterIds) ? scene.characterIds : [];
  const assigned = (project.characters ?? [])
    .filter((character) => sceneCharacterIds.includes(character.id) && Boolean(character.referenceImageUrl?.trim()))
    .slice(0, 4);
  const references: Buffer[] = [];
  for (const character of assigned) {
    const url = character.referenceImageUrl!.trim();
    let bytes: Buffer | null = null;
    const local = /^\/api\/projects\/([a-f0-9-]{36})\/assets\/([a-f0-9-]{36})\/([a-f0-9-]{36}\.(?:png|jpe?g|webp))$/i.exec(url);
    if (local) {
      const [, sourceProjectId, sourceSceneId] = local;
      const [ownedScene] = await db.select({ id: scenesTable.id }).from(scenesTable).where(and(
        eq(scenesTable.id, sourceSceneId),
        eq(scenesTable.projectId, sourceProjectId),
        eq(scenesTable.userId, userId),
      )).limit(1);
      if (!ownedScene) throw new Error(`The reference image for ${character.name} is not an image owned by this account.`);
      bytes = await readGeneratedAsset(url, sourceProjectId, sourceSceneId);
    } else if (/^https:\/\//i.test(url)) {
      bytes = await downloadPublicHttps(url, 8 * 1024 * 1024);
    } else {
      throw new Error(`The reference image for ${character.name} must be an HTTPS image or a saved image from this project.`);
    }
    if (!bytes) throw new Error(`The reference image for ${character.name} is unavailable. Replace it or remove the reference before generating.`);
    try {
      validateUploadedImage(bytes);
    } catch {
      throw new Error(`The reference image for ${character.name} must be a JPEG, PNG, or WebP image.`);
    }
    references.push(await convertImageToWebp(bytes));
  }
  return references;
}

function scenePrompt(project: typeof projectsTable.$inferSelect, scene: typeof scenesTable.$inferSelect) {
  const sceneCharacterIds = Array.isArray(scene.characterIds) ? scene.characterIds : [];
  const characterBible = (project.characters ?? [])
    .filter((character) => sceneCharacterIds.includes(character.id))
    .map((character) =>
      `${character.name}: ${character.description}. Clothing: ${character.costume}.`,
    );
  return [
    project.visualStyle || project.videoType,
    `Scene: ${scene.title}.`,
    scene.description,
    scene.imagePrompt,
    `Shot size: ${scene.shotType}.`,
    `Camera movement: ${scene.cameraMovement}.`,
    `Location: ${scene.location}.`,
    `Lighting: ${scene.lighting}.`,
    characterBible.length ? `Character continuity bible: ${characterBible.join(" ")}` : "",
    "EXACT SCENE EVENT LOCK: The scene description and image prompt define the only event allowed in this clip. Reproduce that event literally and chronologically. Do not add a new action, reaction, gesture, prop, character, movement, or ending. Do not skip or replace the described event with atmosphere or a generic portrait.",
    "CHARACTER AND PROP CONTINUITY: Keep the same character identities, face details, hair, age, body proportions, clothing, color palette, and named props. Preserve which hand holds each object and where objects are located.",
    "RESTRAINED MOTION / HAND CONTROL: Render one continuous, physically plausible action at normal real-time speed. Perform only the explicitly described movement. When no hand action is specified, both hands stay relaxed in a natural resting position with minimal motion. No fidgeting, waving, pointing, hand flourishes, idle gestures, or extra reactions. Keep posture stable; use only the movement necessary to show the stated event. Avoid slow motion, frozen posing, ghosting, double exposure, frame blending, motion trails, flicker, duplicate people, extra fingers, warped anatomy, sliding feet and object teleportation.",
  ].filter(Boolean).join("\n");
}

function assetResult(job: typeof studioJobsTable.$inferSelect): Array<{
  id: string;
  url: string;
  type: "image" | "video";
  prompt: string;
  createdAt: string;
}> {
  const values = job.result?.assets;
  return Array.isArray(values) ? values as Array<{
    id: string;
    url: string;
    type: "image" | "video";
    prompt: string;
    createdAt: string;
  }> : [];
}

async function persistJobResult(
  job: typeof studioJobsTable.$inferSelect,
  result: Record<string, unknown>,
  progress: number,
  message: string,
): Promise<void> {
  await db.update(studioJobsTable).set({
    result,
    progress,
    message,
    updatedAt: new Date(),
  }).where(eq(studioJobsTable.id, job.id));
  job.result = result;
}

async function completeSceneAssetJob(
  job: typeof studioJobsTable.$inferSelect,
  scene: typeof scenesTable.$inferSelect,
  assets: Array<{ id: string; url: string; type: "image" | "video"; prompt: string; createdAt: string }>,
): Promise<void> {
  if (!assets.length) throw new Error("No generated media was saved for this scene.");
  const history: SceneAssetVersion[] = [...(scene.assetHistory ?? [])];
  if (scene.assetUrl && (scene.assetType === "image" || scene.assetType === "video")) {
    history.push({
      id: randomUUID(),
      url: scene.assetUrl,
      type: scene.assetType,
      prompt: scene.imagePrompt,
      createdAt: scene.updatedAt.toISOString(),
    });
  }
  history.push(...assets);
  await db.transaction(async (tx) => {
    await tx.update(scenesTable).set({
      assetUrl: assets[0].url,
      assetType: assets[0].type,
      assetHistory: history.slice(-50),
      updatedAt: new Date(),
    }).where(and(
      eq(scenesTable.id, scene.id),
      eq(scenesTable.projectId, scene.projectId),
      eq(scenesTable.userId, scene.userId),
    ));
    await tx.update(projectsTable).set({ status: "editing", progress: 45 })
      .where(and(eq(projectsTable.id, job.projectId), eq(projectsTable.userId, job.userId)));
    await tx.update(studioJobsTable).set({
      status: "completed",
      stage: "completed",
      progress: 100,
      message: assets[0].type === "image" ? "Scene image generated and saved." : "Scene video generated and saved.",
      error: null,
      completedAt: new Date(),
      updatedAt: new Date(),
    }).where(eq(studioJobsTable.id, job.id));
  });
}

async function getJobScene(job: typeof studioJobsTable.$inferSelect) {
  const input = job.input as JobInput;
  if (!input.sceneId) throw new Error("This generation job is missing its scene.");
  const [project] = await db.select().from(projectsTable).where(and(
    eq(projectsTable.id, job.projectId),
    eq(projectsTable.userId, job.userId),
  )).limit(1);
  if (!project) throw new Error("The project for this job no longer exists.");
  const [scene] = await db.select().from(scenesTable).where(and(
    eq(scenesTable.id, input.sceneId),
    eq(scenesTable.projectId, job.projectId),
    eq(scenesTable.userId, job.userId),
  )).limit(1);
  if (!scene) throw new Error("The scene for this job no longer exists.");
  return { input, project, scene };
}

async function processImageJob(job: typeof studioJobsTable.$inferSelect): Promise<void> {
  const { input, project, scene } = await getJobScene(job);
  if (input.approvePotentialCharges !== true) {
    throw new Error("Explicit confirmation is required before a generation provider can be used.");
  }
  if (input.providerKeyId === AI_HORDE_PROVIDER_KEY && input.acceptAiHordePrivacy !== true) {
    throw new Error("Explicit consent is required before sharing this prompt with anonymous AI Horde.");
  }
  const prompt = scenePrompt(project, scene);
  const characterReferences = input.providerKeyId === AI_HORDE_PROVIDER_KEY
    ? await assignedCharacterReferenceImages(project, scene, job.userId)
    : [];
  const outputCount = input.providerKeyId === AI_HORDE_PROVIDER_KEY ? 1 : Math.max(1, Math.min(input.outputs ?? 1, 4));
  const outputAssets = assetResult(job);
  while (outputAssets.length < outputCount) {
    const requestedModel = input.model || "black-forest-labs/flux-schnell";
    let bytes: Buffer;
    if (input.providerKeyId === FREE_TEST_PROVIDER_KEY) {
      bytes = Buffer.from(createTestImage(prompt));
    } else if (input.providerKeyId === AI_HORDE_PROVIDER_KEY) {
      if (!requestedModel.trim()) throw new Error("Choose an active AI Horde image model before starting generation.");
      const activeModels = await listAiHordeModels();
      if (!activeModels.some((item) => item.name === requestedModel)) {
        throw new Error("The selected AI Horde model is no longer active. Refresh the model list and choose an available model; no generation request was sent.");
      }
      const savedResult = { ...(job.result ?? {}) };
      let requestId = typeof savedResult.aiHordeRequestId === "string" ? savedResult.aiHordeRequestId : "";
      if (!requestId) {
        if (savedResult.aiHordeSubmitState === "sending" || savedResult.aiHordeSubmitState === "submitted") {
          throw new Error("AI Horde submission outcome is unknown. To avoid duplicate anonymous generations, this job was not submitted again; start a new request only if needed.");
        }
        savedResult.aiHordeSubmitState = "sending";
        savedResult.aiHordeModel = requestedModel;
        await updateJob(job.id, { result: savedResult, stage: "provider_request", progress: 8, message: "Sending one anonymous image request to AI Horde." });
        job.result = savedResult;
        requestId = await submitAiHordeImage(prompt, requestedModel, characterReferences);
        savedResult.aiHordeSubmitState = "submitted";
        savedResult.aiHordeRequestId = requestId;
        await updateJob(job.id, { result: savedResult, stage: "provider_request", progress: 10, message: "AI Horde accepted the anonymous request; waiting for an eligible worker." });
        job.result = savedResult;
      }
      bytes = await waitForAiHordeImage(requestId, async (status) => {
        const update = describeAiHordeStatus(status);
        await updateJob(job.id, { stage: "provider_request", progress: update.progress, message: update.message });
      });
    } else {
      bytes = await callMediaProvider(job, "image", input.providerKeyId, "provider_request", async (provider, key) => {
      const providerModel = provider === "replicate"
        ? (requestedModel.includes("/") ? requestedModel : "black-forest-labs/flux-schnell")
        : provider === "openai"
          ? (requestedModel.startsWith("gpt-") ? requestedModel : "gpt-image-1")
          : provider === "huggingface"
            ? (input.model || "black-forest-labs/FLUX.1-schnell")
            : requestedModel;
      const imageResolution = ([512, 768, 1024] as const).find((value) => value === input.resolution) ?? 1024;
      const bytes = await generateStill(
        provider,
        key,
        prompt,
        providerModel,
        imageResolution,
        { seed: typeof input.seed === "number" ? input.seed : null, negativePrompt: typeof input.negativePrompt === "string" ? input.negativePrompt : null },
      );
      return bytes;
      });
    }
    const asset = await saveGeneratedAsset(project.id, scene.id, "image", bytes);
    // The first clean single-character still becomes that character's reusable visual reference.
    const sceneCharacterIds = Array.isArray(scene.characterIds) ? scene.characterIds : [];
    if (sceneCharacterIds.length === 1) {
      const [characterId] = sceneCharacterIds;
      const currentCharacters = project.characters ?? [];
      let changed = false;
      const updatedCharacters = currentCharacters.map((character) => {
        if (character.id !== characterId || character.referenceImageUrl?.trim()) return character;
        changed = true;
        return { ...character, referenceImageUrl: asset.url };
      });
      if (changed) {
        await db.update(projectsTable).set({ characters: updatedCharacters }).where(and(
          eq(projectsTable.id, project.id),
          eq(projectsTable.userId, job.userId),
        ));
      }
    }
    const saved = {
      id: asset.id,
      url: asset.url,
      type: "image" as const,
      prompt: scene.imagePrompt,
      createdAt: new Date().toISOString(),
    };
    outputAssets.push(saved);
    await persistJobResult(job, { sceneId: scene.id, assets: outputAssets }, 25 + outputAssets.length * 12, `Saved image ${outputAssets.length} of ${outputCount}.`);
  }
  await completeSceneAssetJob(job, scene, outputAssets);
}

async function processVideoJob(job: typeof studioJobsTable.$inferSelect): Promise<void> {
  const { input, project, scene } = await getJobScene(job);
  if (input.approvePotentialCharges !== true) {
    throw new Error("Explicit confirmation is required before a generation provider can be used.");
  }
  let assets = assetResult(job);
  if (!assets.length) {
    const prompt = scenePrompt(project, scene);
    const referenceImage = input.mode === "image" && scene.assetUrl
      ? await readGeneratedAsset(scene.assetUrl, project.id, scene.id)
      : null;
    const reference = input.mode === "image" && scene.assetUrl
      ? referenceImage
        ? `data:image/png;base64,${referenceImage.toString("base64")}`
        : scene.assetUrl.startsWith("https://")
          ? scene.assetUrl
          : null
      : undefined;
    if (input.mode === "image" && !reference) {
      throw new Error("The source image is not available as a public URL or generated scene asset.");
    }
    await updateJob(job.id, {
      stage: "provider_request",
      progress: 20,
      message: "Generating a video clip. The provider may take several minutes.",
    });
    const requestedModel = input.model?.trim() ?? "";
    const generatedVideo = await callMediaProvider(job, "video", input.providerKeyId, "provider_request", (provider, key) => {
      const falDefault = input.mode === "image"
        ? "minimax/h3-max/image-to-video"
        : "minimax/h3-max/text-to-video";
      const segments = requestedModel.split("/").filter(Boolean).length;
      const model = provider === "fal"
        ? (segments >= 3 ? requestedModel : falDefault)
        : provider === "agnes"
          ? (requestedModel || "agnes-video-2.5")
          : provider === "magic-hour"
            ? (requestedModel || "ltx-2.5")
            : provider === "local-video-worker"
              ? (requestedModel || "wan2.2")
              : provider === "ella-kaggle-studio"
                ? (requestedModel || "ella-studio")
          : (segments === 2 ? requestedModel : "minimax/video-01");
      return generateVideo(
        provider,
        key,
        model,
        prompt,
        reference ?? undefined,
        scene.durationSeconds,
        project.aspectRatio,
      );
    });
    const video = await trimGeneratedVideo(generatedVideo, scene.durationSeconds);
    const savedAsset = await saveGeneratedAsset(project.id, scene.id, "video", video);
    assets = [{
      id: savedAsset.id,
      url: savedAsset.url,
      type: "video",
      prompt: scene.imagePrompt,
      createdAt: new Date().toISOString(),
    }];
    await persistJobResult(job, { sceneId: scene.id, assets }, 85, "Video clip saved; updating the scene.");
  }
  await completeSceneAssetJob(job, scene, assets);
}

async function processVoiceJob(job: typeof studioJobsTable.$inferSelect): Promise<void> {
  const { input, scene } = await getJobScene(job);
  if (input.approvePotentialCharges !== true) {
    throw new Error("Explicit confirmation is required before a generation provider can be used.");
  }
  let voiceUrl = typeof job.result?.voiceUrl === "string" ? job.result.voiceUrl : "";
  if (!voiceUrl) {
    await updateJob(job.id, {
      stage: "provider_request",
      progress: 20,
      message: "Generating spoken narration.",
    });
    const voice = input.providerKeyId === FREE_TEST_PROVIDER_KEY
      ? Buffer.from(createTestWav(Math.max(1, scene.durationSeconds)))
      : input.providerKeyId === PIPER_LOCAL_PROVIDER_KEY
        ? await generatePiperNarration(scene.narration)
        : await callMediaProvider(job, "voice", input.providerKeyId, "provider_request", (provider, key) =>
          generateNarration(provider, key, input.voiceId || "alloy", scene.narration));
    const saved = await saveGeneratedAsset(scene.projectId, scene.id, "voice", voice);
    voiceUrl = saved.url;
    await persistJobResult(job, { sceneId: scene.id, voiceUrl }, 85, "Narration saved; attaching it to the scene.");
  }
  await db.transaction(async (tx) => {
    await tx.update(scenesTable).set({ voiceUrl, updatedAt: new Date() }).where(and(
      eq(scenesTable.id, scene.id),
      eq(scenesTable.projectId, scene.projectId),
      eq(scenesTable.userId, scene.userId),
    ));
    await tx.update(studioJobsTable).set({
      status: "completed",
      stage: "completed",
      progress: 100,
      message: "Narration generated and saved.",
      error: null,
      completedAt: new Date(),
      updatedAt: new Date(),
    }).where(eq(studioJobsTable.id, job.id));
  });
}

async function processExportJob(job: typeof studioJobsTable.$inferSelect): Promise<void> {
  const input = job.input as JobInput;
  const [project] = await db.select().from(projectsTable)
    .where(and(eq(projectsTable.id, job.projectId), eq(projectsTable.userId, job.userId)))
    .limit(1);
  if (!project) throw new Error("The project for this job no longer exists.");
  const scenes = await db.select().from(scenesTable).where(and(
    eq(scenesTable.projectId, project.id),
    eq(scenesTable.userId, job.userId),
  )).orderBy(asc(scenesTable.sortOrder), asc(scenesTable.createdAt));
  await updateJob(job.id, {
    stage: "rendering",
    progress: 25,
    message: "Rendering video with FFmpeg.",
  });
  await db.update(projectsTable).set({ status: "exporting", progress: 80 })
    .where(and(eq(projectsTable.id, project.id), eq(projectsTable.userId, job.userId)));
  const outputPath = await renderMp4(
    job.userId,
    project.id,
    scenes,
    input.resolution ?? 1080,
    input.fps ?? 30,
    project.aspectRatio,
    input.includeSubtitles !== false,
    project.musicUrl,
    project.musicVolume,
    input.format ?? "mp4",
    input.codec ?? "h264",
    project.id,
    input.subtitleStyle ?? "classic",
    project.soundEffectsUrl,
    project.soundEffectsVolume,
    project.brandKit,
  );
  const downloadUrl = `/api/projects/${project.id}/export/file`;
  const cloudExport = isCloudinaryStorageEnabled()
    ? await saveGeneratedAsset(project.id, randomUUID(), "video", await readFile(outputPath))
    : null;
  const finalDownloadUrl = cloudExport?.url ?? downloadUrl;
  await db.transaction(async (tx) => {
    await tx.update(projectsTable).set({
      exportPath: outputPath,
      exportUrl: finalDownloadUrl,
      exportContentType: input.format === "webm" ? "video/webm" : "video/mp4",
      status: "completed",
      progress: 100,
    }).where(and(eq(projectsTable.id, project.id), eq(projectsTable.userId, job.userId)));
    await tx.update(studioJobsTable).set({
      status: "completed",
      stage: "completed",
      progress: 100,
      message: input.format === "webm" ? "WebM export is ready to download." : "MP4 export is ready to download.",
      result: { downloadUrl: finalDownloadUrl },
      error: null,
      completedAt: new Date(),
      updatedAt: new Date(),
    }).where(eq(studioJobsTable.id, job.id));
  });
}

async function processNextJob(): Promise<void> {
  const job = await claimNextJob();
  if (!job) return;
  try {
    const jobProviderKeyId = String((job.input as JobInput).providerKeyId ?? "");
    const localFreeVoice = job.jobType === "voice"
      && [FREE_TEST_PROVIDER_KEY, PIPER_LOCAL_PROVIDER_KEY].includes(jobProviderKeyId);
    const localFreeVideo = job.jobType === "video" && Boolean(jobProviderKeyId) && ["local-video-worker", "ella-kaggle-studio"].includes((await db.select({ provider: providerKeysTable.provider }).from(providerKeysTable).where(and(
      eq(providerKeysTable.id, jobProviderKeyId),
      eq(providerKeysTable.userId, job.userId),
      eq(providerKeysTable.serviceType, "video"),
    )).limit(1))[0]?.provider ?? "");
    if (job.jobType !== "export" && !localFreeVoice && !localFreeVideo && await isZeroSpendMode(job.userId)) {
      throw new Error(ZERO_SPEND_ERROR);
    }
    if (job.jobType === "script") {
      await processScriptJob(job);
    } else if (job.jobType === "export") {
      await processExportJob(job);
    } else if (job.jobType === "image") {
      await processImageJob(job);
    } else if (job.jobType === "video") {
      await processVideoJob(job);
    } else if (job.jobType === "voice") {
      await processVoiceJob(job);
    } else {
      throw new Error("Unsupported job type.");
    }
  } catch (error) {
    const message = safeJobError(error);
    await db.transaction(async (tx) => {
      await tx.update(studioJobsTable).set({
        status: "failed",
        stage: "failed",
        progress: 0,
        message: "This job failed. Review the error and retry when ready.",
        error: message,
        completedAt: new Date(),
        updatedAt: new Date(),
      }).where(eq(studioJobsTable.id, job.id));
      if (job.jobType === "script") {
        await tx.update(projectsTable).set({ status: "failed", progress: 0 })
          .where(and(eq(projectsTable.id, job.projectId), eq(projectsTable.userId, job.userId)));
      } else {
        await tx.update(projectsTable).set({ status: "editing", progress: 45 })
          .where(and(eq(projectsTable.id, job.projectId), eq(projectsTable.userId, job.userId)));
      }
    });
    logger.warn({ jobId: job.id, jobType: job.jobType, error: message }, "Studio job failed");
  }
}

async function recoverInterruptedJobs(): Promise<void> {
  const running = await db.select().from(studioJobsTable)
    .where(eq(studioJobsTable.status, "running"));
  for (const job of running) {
    if (job.jobType === "script" && job.stage === "provider_request" && !job.result) {
      await updateJob(job.id, {
        status: "failed",
        stage: "interrupted",
        message: "The provider request was interrupted. Retry manually to avoid repeating a possibly billable request.",
        error: "The server stopped while waiting for the provider. Its final response is unknown.",
        completedAt: new Date(),
      });
      await db.update(projectsTable).set({ status: "failed", progress: 0 })
        .where(and(eq(projectsTable.id, job.projectId), eq(projectsTable.userId, job.userId)));
    } else {
      await updateJob(job.id, {
        status: "queued",
        message: "Resuming from the last saved stage.",
      });
    }
  }
}

let workerStarted = false;
let processing = false;

export async function startStudioJobWorker(): Promise<void> {
  if (workerStarted) return;
  workerStarted = true;
  try {
    await recoverInterruptedJobs();
  } catch (error) {
    logger.error({ err: error }, "Could not recover studio jobs");
  }
  const timer = setInterval(() => {
    if (processing) return;
    processing = true;
    void processNextJob()
      .catch((error) => logger.error({ err: error }, "Studio job worker failed"))
      .finally(() => { processing = false; });
  }, 1500);
  timer.unref();
}
