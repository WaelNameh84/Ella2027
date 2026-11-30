import { timingSafeEqual } from "node:crypto";
import { Router, type Request, type Response } from "express";
import { registerEllaKaggleUrl } from "../lib/ellaKaggleStudio";

const router = Router();

type WorkerStatus = {
  workerName: string | null;
  workerId: string | null;
  workerUrl: string;
  status: string;
  registeredAt: string;
  lastSeenAt: string;
};

let registeredWorker: WorkerStatus | null = null;

function suppliedWorkerTokens(req: Request): string[] {
  const authorization = req.header("Authorization") ?? "";
  const bearer = authorization.match(/^Bearer\s+(.+)$/i)?.[1]?.trim();
  return [
    bearer,
    req.header("X-Worker-Token"),
    req.header("X-Ella-Worker-Token"),
    req.header("X-Kaggle-Ltx-Token"),
    typeof req.body?.token === "string" ? req.body.token : undefined,
    typeof req.body?.worker_token === "string" ? req.body.worker_token : undefined,
  ].filter((value): value is string => typeof value === "string" && value.trim().length > 0)
    .map((value) => value.trim());
}

function workerTokenMatches(candidates: string[]): boolean {
  const expectedTokens = [
    process.env.WORKER_TOKEN,
    process.env.ELLA_KAGGLE_WORKER_TOKEN,
    process.env.KAGGLE_LTX_WORKER_TOKEN,
  ].map((value) => value?.trim()).filter((value): value is string => Boolean(value));

  return candidates.some((candidate) => {
    const supplied = Buffer.from(candidate);
    return expectedTokens.some((expected) => {
      const configured = Buffer.from(expected);
      return configured.length === supplied.length && timingSafeEqual(configured, supplied);
    });
  });
}

function normalizedWorkerUrl(value: unknown): string | null {
  if (typeof value !== "string" || value.trim().length > 1000) return null;
  try {
    const url = new URL(value.trim());
    if (url.protocol !== "https:" || url.username || url.password) return null;
    return url.toString().replace(/\/$/, "");
  } catch {
    return null;
  }
}

router.post("/register", (req: Request, res: Response): void => {
  if (!workerTokenMatches(suppliedWorkerTokens(req))) {
    res.status(401).json({ error: "Invalid worker token." });
    return;
  }

  const workerUrl = normalizedWorkerUrl(req.body?.worker_url ?? req.body?.url);
  if (!workerUrl) {
    res.status(400).json({ error: "A valid HTTPS worker_url or url is required." });
    return;
  }

  // Register the same URL used by the provider test and generation adapter.
  // Without this bridge, worker registration succeeds but the Studio key stays unavailable.
  const providerConnected = suppliedWorkerTokens(req).some((token) => registerEllaKaggleUrl(workerUrl, token));
  if (!providerConnected) {
    res.status(401).json({ error: "Worker token could not activate the Ella Kaggle provider." });
    return;
  }

  const workerNameValue = req.body?.worker_name ?? req.body?.name;
  const workerIdValue = req.body?.worker_id;
  const workerName = typeof workerNameValue === "string" ? workerNameValue.trim().slice(0, 120) || null : null;
  const workerId = typeof workerIdValue === "string" ? workerIdValue.trim().slice(0, 160) || null : null;
  const requestedStatus = typeof req.body?.status === "string" ? req.body.status.trim().toLowerCase() : "";
  const status = requestedStatus && ["online", "ready", "running", "busy", "offline"].includes(requestedStatus)
    ? requestedStatus
    : "online";
  const now = new Date().toISOString();

  registeredWorker = {
    workerName,
    workerId,
    workerUrl,
    status,
    registeredAt: registeredWorker?.registeredAt ?? now,
    lastSeenAt: now,
  };

  res.status(200).json({ ok: true, worker: registeredWorker });
});

export default router;
