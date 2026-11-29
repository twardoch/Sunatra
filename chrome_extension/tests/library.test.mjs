// this_file: chrome_extension/tests/library.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { parseIndex, readSunoPage, scanLibrary } from "../library.mjs";

const first = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const second = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";

test("all pages are merged by clip ID, with cumulative progress", async () => {
  const pages = new Map([
    [null, { clips: [{ id: first, title: "Étude" }], has_more: true, next_cursor: "another" }],
    ["another", { clips: [{ id: first, title: "Duplicate", liked: false }, { id: second }], has_more: false }],
  ]);
  const progress = [];
  const data = await scanLibrary(cursor => pages.get(cursor), (...update) => progress.push(update));
  assert.deepEqual(progress, [[1, 1], [2, 2]]);
  assert.equal(data.schema, "sunatra.library.v1");
  assert.deepEqual(data.clips, { [first]: { title: "Étude", liked: false }, [second]: {} });
  assert.equal(new Date(data.exported_at).toISOString(), data.exported_at);
});

test("partial, malformed and cross-account scans fail without an export", async () => {
  await assert.rejects(scanLibrary(() => { throw new Error("HTTP 429"); }, () => {}), /429/);
  await assert.rejects(scanLibrary(() => ({ clips: [] }), () => {}), /unexpected library page/);
  await assert.rejects(scanLibrary(() => ({
    clips: [], has_more: true, next_cursor: "same",
  }), () => {}), /repeated page cursor/);
  await assert.rejects(scanLibrary(() => ({
    clips: [], has_more: true,
  }), () => {}), /missing or repeated/);
  await assert.rejects(scanLibrary(cursor => ({
    clips: [], has_more: cursor === null, next_cursor: "next", account: cursor,
  }), () => {}), /account changed/);
});

test("the local index accepts UUIDs only and distinguishes an empty inventory", () => {
  assert.deepEqual(parseIndex({ schema: "sunatra.local.v1", clip_ids: [first, first.toUpperCase()] }), [first]);
  assert.deepEqual(parseIndex({ schema: "sunatra.local.v1", clip_ids: [] }), []);
  assert.throws(() => parseIndex({ schema: "sunatra.local.v1", clip_ids: ["../../bad"] }), /local index/);
  assert.throws(() => parseIndex({ schema: "sunatra.library.v1", clip_ids: [first] }), /local index/);
});

test("the in-page request scopes the feed to the owner and strips raw metadata and credentials", async t => {
  globalThis.window = {
    localStorage: { getItem: () => '{"identity":{"id":"owner"}}' },
    Clerk: { session: { getToken: async () => "fixture-token" } },
  };
  t.after(() => { delete globalThis.window; });

  const raw = [{
    id: first.toUpperCase(), user_id: "owner", title: "Étude", display_name: "Artist",
    created_at: "2026-11-29", model_name: "v6", is_liked: false,
    cover_image_url: "https://cdn1.suno.ai/cover.png",
    metadata: { prompt: "Lyrics", tags: "jazz", duration: 0 },
    audio_url: "https://example.invalid/stream.m4a", token: "fixture-token",
  }, { id: second, user_id: "other" }];
  t.mock.method(globalThis, "fetch", (url, options) => {
    assert.equal(url, "https://studio-api-prod.suno.com/api/feed/v3");
    assert.equal(options.headers.authorization, "Bearer fixture-token");
    assert.deepEqual(JSON.parse(options.body).filters, {
      trashed: "False", user: { presence: "True", userId: "owner" },
    });
    return new Response(JSON.stringify({ clips: raw, has_more: false, next_cursor: null }));
  });

  const result = await readSunoPage(null, "fixture-device");
  assert.equal(result.has_more, false);
  assert.deepEqual(result.clips, [{
    id: first, title: "Étude", artist: "Artist", created_at: "2026-11-29", model: "v6",
    liked: false, cover_url: "https://cdn1.suno.ai/cover.png", lyrics: "Lyrics", tags: "jazz", duration: 0,
  }]);
  assert.doesNotMatch(JSON.stringify(result), /fixture-token|audio_url|user_id|owner/);
});
