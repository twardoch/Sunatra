// this_file: chrome_extension/tests/library.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { parseIndex, readSunoPage, scanLibrary } from "../library.mjs";

const first = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const second = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const owner = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

function sessionToken(claims = {}) {
	const values = {
		sid: "fixture-session",
		"suno.com/claims/user_id": owner,
		exp: Math.floor(Date.now() / 1000) + 300,
		iat: Math.floor(Date.now() / 1000),
		...claims,
	};
	return `header.${Buffer.from(JSON.stringify(values)).toString("base64url")}.fixture-signature`;
}

function sunoPage(t, cookie = `__session=${sessionToken()}`) {
	globalThis.location = { origin: "https://suno.com" };
	globalThis.document = { cookie };
	t.after(() => {
		delete globalThis.location;
		delete globalThis.document;
	});
}

test("all pages are merged by clip ID, with cumulative progress", async () => {
	const pages = new Map([
		[
			null,
			{
				clips: [{ id: first, title: "Étude" }],
				has_more: true,
				next_cursor: "another",
			},
		],
		[
			"another",
			{
				clips: [
					{ id: first, title: "Duplicate", liked: false },
					{ id: second },
				],
				has_more: false,
			},
		],
	]);
	const progress = [];
	const data = await scanLibrary(
		(cursor) => pages.get(cursor),
		(...update) => progress.push(update),
	);
	assert.deepEqual(progress, [
		[1, 1],
		[2, 2],
	]);
	assert.equal(data.schema, "sunatra.library.v1");
	assert.deepEqual(data.clips, {
		[first]: { title: "Étude", liked: false },
		[second]: {},
	});
	assert.equal(new Date(data.exported_at).toISOString(), data.exported_at);
});

test("partial, malformed and cross-account scans fail without an export", async () => {
	await assert.rejects(
		scanLibrary(
			() => {
				throw new Error("HTTP 429");
			},
			() => {},
		),
		/429/,
	);
	await assert.rejects(
		scanLibrary(
			() => ({ clips: [] }),
			() => {},
		),
		/unexpected library page/,
	);
	await assert.rejects(
		scanLibrary(
			() => ({
				clips: [],
				has_more: true,
				next_cursor: "same",
			}),
			() => {},
		),
		/repeated page cursor/,
	);
	await assert.rejects(
		scanLibrary(
			() => ({
				clips: [],
				has_more: true,
			}),
			() => {},
		),
		/missing or repeated/,
	);
	await assert.rejects(
		scanLibrary(
			(cursor) => ({
				clips: [],
				has_more: cursor === null,
				next_cursor: "next",
				account: cursor,
			}),
			() => {},
		),
		/account changed/,
	);
});

test("the local index accepts UUIDs only and distinguishes an empty inventory", () => {
	assert.deepEqual(
		parseIndex({
			schema: "sunatra.local.v1",
			clip_ids: [first, first.toUpperCase()],
		}),
		[first],
	);
	assert.deepEqual(
		parseIndex({ schema: "sunatra.local.v1", clip_ids: [] }),
		[],
	);
	assert.throws(
		() => parseIndex({ schema: "sunatra.local.v1", clip_ids: ["../../bad"] }),
		/local index/,
	);
	assert.throws(
		() => parseIndex({ schema: "sunatra.library.v1", clip_ids: [first] }),
		/local index/,
	);
});

test("the in-page request scopes the feed to the owner and strips raw metadata and credentials", async (t) => {
	const token = sessionToken();
	const visitor = sessionToken({ "suno.com/claims/visitor": true, iat: 9e9 });
	const expired = sessionToken({ exp: 1, iat: 9e9 });
	sunoPage(
		t,
		`__session=broken; __session=${visitor}; __session=${token}; __session=${expired}`,
	);

	const raw = [
		{
			id: first.toUpperCase(),
			user_id: owner,
			title: "Étude",
			display_name: "Artist",
			created_at: "2026-11-29",
			model_name: "v6",
			is_liked: false,
			cover_image_url: "https://cdn1.suno.ai/cover.png",
			metadata: { prompt: "Lyrics", tags: "jazz", duration: 0 },
			audio_url: "https://example.invalid/stream.m4a",
			token,
		},
		{ id: second, user_id: "other" },
	];
	t.mock.method(globalThis, "fetch", (url, options) => {
		assert.equal(options.headers.authorization, `Bearer ${token}`);
		if (url.endsWith("/api/session/")) {
			assert.equal(url, "https://suno.com/a/api/session/");
			return Response.json({
				user: { id: owner, email: "private@example.invalid" },
			});
		}
		assert.equal(url, "https://suno.com/a/api/feed/v3");
		assert.deepEqual(JSON.parse(options.body).filters, {
			trashed: "False",
			user: { presence: "True", userId: owner },
		});
		return new Response(
			JSON.stringify({ clips: raw, has_more: false, next_cursor: null }),
		);
	});

	const result = await readSunoPage(null, "fixture-device");
	assert.equal(result.has_more, false);
	assert.deepEqual(result.clips, [
		{
			id: first,
			title: "Étude",
			artist: "Artist",
			created_at: "2026-11-29",
			model: "v6",
			liked: false,
			cover_url: "https://cdn1.suno.ai/cover.png",
			lyrics: "Lyrics",
			tags: "jazz",
			duration: 0,
		},
	]);
	assert.doesNotMatch(
		JSON.stringify(result),
		/fixture-signature|audio_url|user_id|cccccccc|private@example|fixture-session/,
	);
});

test("expired and visitor-only cookies make no authenticated API request", async (t) => {
	const visitor = sessionToken({ "suno.com/claims/visitor": true });
	const expired = sessionToken({ exp: 1 });
	sunoPage(t, `__session=${visitor}; __session=${expired}`);
	const request = t.mock.method(globalThis, "fetch");
	const result = await readSunoPage(null, "fixture-device");
	assert.match(result.error, /No active Suno session/);
	assert.equal(request.mock.callCount(), 0);
});

test("an authoritative session for a different user rejects even a one-page scan", async (t) => {
	sunoPage(t);
	const request = t.mock.method(globalThis, "fetch", () =>
		Response.json({ user: { id: first } }),
	);
	const result = await readSunoPage(null, "fixture-device");
	assert.match(result.error, /session does not match/);
	assert.equal(request.mock.callCount(), 1);
});

for (const switchDuring of ["identity lookup", "final response"]) {
	test(`switching accounts during the ${switchDuring} keeps the previous export`, async (t) => {
		const oldLibrary = {
			schema: "sunatra.library.v1",
			clips: { [first]: { title: "Saved" } },
		};
		let saved = oldLibrary;
		let currentCursor = null;
		const switchAccount = () => {
			document.cookie = `__session=${sessionToken({ sid: "another-session" })}`;
		};
		sunoPage(t);
		t.mock.method(globalThis, "fetch", (url, options) => {
			if (url.endsWith("/api/session/")) {
				if (currentCursor && switchDuring === "identity lookup")
					switchAccount();
				return Response.json({ user: { id: owner } });
			}
			const { cursor } = JSON.parse(options.body);
			if (!cursor)
				return Response.json({
					clips: [],
					has_more: true,
					next_cursor: "last",
				});
			return {
				ok: true,
				json: async () => {
					switchAccount();
					return { clips: [], has_more: false };
				},
			};
		});
		await assert.rejects(async () => {
			saved = await scanLibrary(
				(cursor) => {
					currentCursor = cursor;
					return readSunoPage(cursor, "fixture-device");
				},
				() => {},
			);
		}, /account changed/);
		assert.strictEqual(saved, oldLibrary);
	});
}
