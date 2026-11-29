import test from "node:test";
import assert from "node:assert/strict";
import { saveGeneratedAsset, readGeneratedAsset } from "../src/lib/studioAssets.ts";

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

test("Cloudinary uploads and reads back generated video when all credentials are configured", async (t) => {
  const names = ["CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"];
  const previous = Object.fromEntries(names.map((name) => [name, process.env[name]]));
  const originalFetch = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = originalFetch;
    for (const name of names) {
      if (previous[name] === undefined) delete process.env[name];
      else process.env[name] = previous[name];
    }
  });
  process.env.CLOUDINARY_CLOUD_NAME = "ella-test-cloud";
  process.env.CLOUDINARY_API_KEY = "test-api-key";
  process.env.CLOUDINARY_API_SECRET = "test-api-secret";

  const bytes = Buffer.from("mock-mp4-content");
  const url = "https://res.cloudinary.com/ella-test-cloud/video/upload/ella-test.mp4";
  const calls = [];
  globalThis.fetch = async (target, init = {}) => {
    calls.push({ target: String(target), method: init.method ?? "GET" });
    if (init.method === "POST") return jsonResponse({ secure_url: url });
    if (String(target) === url) return new Response(bytes, { status: 200 });
    throw new Error("Unexpected Cloudinary request: " + String(target));
  };

  const saved = await saveGeneratedAsset(
    "00000000-0000-4000-8000-000000000001",
    "00000000-0000-4000-8000-000000000002",
    "video",
    bytes,
  );
  assert.equal(saved.url, url);
  assert.equal(saved.contentType, "video/mp4");
  assert.match(calls[0].target, /api\.cloudinary\.com\/v1_1\/ella-test-cloud\/video\/upload/);
  assert.equal(calls[0].method, "POST");

  const restored = await readGeneratedAsset(saved.url, "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002");
  assert.deepEqual(restored, bytes);
  assert.equal(calls[1].method, "GET");
});

test("Cloudinary partial configuration fails clearly instead of silently falling back to local disk", async (t) => {
  const names = ["CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"];
  const previous = Object.fromEntries(names.map((name) => [name, process.env[name]]));
  t.after(() => {
    for (const name of names) {
      if (previous[name] === undefined) delete process.env[name];
      else process.env[name] = previous[name];
    }
  });
  delete process.env.CLOUDINARY_API_KEY;
  delete process.env.CLOUDINARY_API_SECRET;
  process.env.CLOUDINARY_CLOUD_NAME = "ella-test-cloud";

  await assert.rejects(
    saveGeneratedAsset(
      "00000000-0000-4000-8000-000000000001",
      "00000000-0000-4000-8000-000000000002",
      "video",
      Buffer.from("mock-mp4-content"),
    ),
    /only partially configured/i,
  );
});
