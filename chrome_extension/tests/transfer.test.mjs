// this_file: chrome_extension/tests/transfer.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { RateLimitError } from "../patience.mjs";
import { fetchMedia, runBatch, waitForDownload } from "../transfer.mjs";

const one = {
	id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
	title: "First",
	created_at: "2026-11-29T12:34:56.123Z",
};
const two = { id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", title: "Second" };

function deps(overrides = {}) {
	const saved = [];
	return {
		saved,
		license: async (clip) => ({
			token: "token",
			key: "key",
			iv: "iv",
			mediaUrl: `https://cdn1.suno.ai/${clip.id}.m4a`,
		}),
		unwrapLicense: async () => ({
			key: new Uint8Array(16),
			iv: new Uint8Array(16),
		}),
		fetchMedia: async (url, onProgress) => {
			onProgress?.(1);
			return new Uint8Array([0, 0, 0, 0x20, 0x66, 0x74, 0x79, 0x70]);
		},
		decrypt: async (bytes) => bytes,
		sniffExtension: () => "m4a",
		encodeMp3: async () => new Uint8Array([0x49, 0x44, 0x33]),
		save: async (bytes, mimeType, filename) => {
			saved.push({ mimeType, filename });
			return `/Downloads/${filename}`;
		},
		...overrides,
	};
}

test("a batch saves each clip with its creation time, title and full clip ID", async () => {
	const { saved, ...stubs } = deps();
	const statuses = new Map();
	const result = await runBatch(
		[one, two],
		{ format: "original", folder: "Sun*" },
		stubs,
		{
			begin: (clip) => ({
				status: (message) => statuses.set(clip.id, message),
			}),
		},
	);
	assert.equal(result.saved.length, 2);
	assert.deepEqual(
		saved.map((entry) => entry.filename),
		[
			`Sun/261129123456 - First [${one.id}].m4a`,
			`Sun/000000000000 - Second [${two.id}].m4a`,
		],
	);
	assert.deepEqual(
		saved.map((entry) => entry.mimeType),
		["audio/mp4", "audio/mp4"],
	);
	assert.deepEqual(result.failed, []);
	assert.equal(statuses.get(one.id), "Saving…");
});

test("a failure is reported and the rest of the batch carries on", async () => {
	const { saved, ...stubs } = deps({
		license: async (clip) => {
			if (clip.id === one.id)
				throw new Error("Suno refused a license (HTTP 403).");
			return {
				token: "token",
				key: "key",
				iv: "iv",
				mediaUrl: "https://cdn1.suno.ai/x.m4a",
			};
		},
	});
	const settled = [];
	const result = await runBatch(
		[one, two],
		{ format: "original", folder: "" },
		stubs,
		{
			settled: (clip) => settled.push(clip.id),
		},
	);
	assert.equal(result.saved.length, 1);
	assert.deepEqual(
		result.failed.map((entry) => entry.message),
		["Suno refused a license (HTTP 403)."],
	);
	assert.deepEqual(settled, [one.id, two.id]);
	assert.deepEqual(
		saved.map((entry) => entry.filename),
		[`000000000000 - Second [${two.id}].m4a`],
	);
});

test("a rate-limited song pauses, then the batch continues with it", async () => {
	const waits = [];
	const statuses = [];
	const licensed = [];
	const { saved, ...stubs } = deps({ wait: async (s) => waits.push(s) });
	const license = stubs.license;
	stubs.license = async (clip) => {
		licensed.push(clip.id);
		if (licensed.length === 1) throw new RateLimitError("slow down", 45);
		return license(clip);
	};
	const result = await runBatch([one, two], { format: "original" }, stubs, {
		begin: () => ({ status: (message) => statuses.push(message) }),
	});
	assert.deepEqual(waits, [45]);
	assert.deepEqual(licensed, [one.id, one.id, two.id]);
	assert.equal(saved.length, 2);
	assert.deepEqual(result.failed, []);
	assert.ok(statuses.some((message) => /Continuing in 45 seconds/.test(message)));
});

test("a batch stops asking once Suno keeps refusing", async () => {
	const waits = [];
	const licensed = [];
	const reasons = [];
	const settled = [];
	const { saved, ...stubs } = deps({
		wait: async (s) => waits.push(s),
		license: async (clip) => {
			licensed.push(clip.id);
			throw new RateLimitError("Suno rate-limited the download.");
		},
	});
	const result = await runBatch([one, two], { format: "original" }, stubs, {
		begin: () => ({ status() {}, fail: (message) => reasons.push(message) }),
		settled: (clip) => settled.push(clip.id),
	});
	assert.deepEqual(waits, [30, 60, 120]);
	assert.deepEqual(licensed, [one.id, one.id, one.id, one.id]);
	assert.deepEqual(
		result.failed.map((entry) => entry.clip.id),
		[one.id, two.id],
	);
	assert.match(reasons[1], /Not started/);
	assert.deepEqual(settled, [one.id, two.id]);
	assert.equal(saved.length, 0);
});

test("MP3 output is encoded, tagged by the caller and saved as audio/mpeg", async () => {
	const { saved, ...stubs } = deps();
	const result = await runBatch(
		[one],
		{ format: "mp3", folder: "Suno" },
		stubs,
	);
	assert.equal(result.saved[0].format, "mp3");
	assert.deepEqual(saved, [
		{
			mimeType: "audio/mpeg",
			filename: `Suno/261129123456 - First [${one.id}].mp3`,
		},
	]);
});

test("an unrecognised container is noted and still saved", async () => {
	const { ...stubs } = deps({ sniffExtension: () => "bin" });
	const notes = [];
	const result = await runBatch(
		[one],
		{ format: "original", folder: "" },
		stubs,
		{
			begin: () => ({ note: (message) => notes.push(message) }),
		},
	);
	assert.equal(result.saved[0].format, "bin");
	assert.deepEqual(notes, ["Unrecognised audio format; saved as .bin"]);
});

test("media fetching rejects non-media responses, empty bodies and short reads", async (t) => {
	const respond = (body, headers = {}, status = 200) => {
		const chunks =
			typeof body === "string" ? [new TextEncoder().encode(body)] : body;
		let index = 0;
		return {
			ok: status >= 200 && status < 300,
			status,
			headers: { get: (name) => headers[name.toLowerCase()] ?? null },
			body: {
				getReader: () => ({
					read: async () =>
						index < chunks.length
							? { done: false, value: chunks[index++] }
							: { done: true },
				}),
			},
		};
	};
	let current = () => respond("<html>", { "content-type": "text/html" });
	const original = globalThis.fetch;
	globalThis.fetch = async () => current();
	t.after(() => {
		globalThis.fetch = original;
	});

	await assert.rejects(
		fetchMedia("https://cdn1.suno.ai/a.m4a", () => {}),
		/not a media file/,
	);

	current = () => respond([], { "content-type": "audio/mp4" });
	await assert.rejects(
		fetchMedia("https://cdn1.suno.ai/a.m4a", () => {}),
		/empty file/,
	);

	current = () =>
		respond([new Uint8Array([1, 2])], {
			"content-type": "audio/mp4",
			"content-length": "9",
		});
	await assert.rejects(
		fetchMedia("https://cdn1.suno.ai/a.m4a", () => {}),
		/Truncated download: 2\/9/,
	);

	current = () => respond("no", {}, 403);
	await assert.rejects(
		fetchMedia("https://cdn1.suno.ai/a.m4a", () => {}),
		/HTTP 403/,
	);
	current = () => respond("slow down", { "retry-after": "45" }, 429);
	await assert.rejects(
		fetchMedia("https://cdn1.suno.ai/a.m4a", () => {}),
		(error) => error instanceof RateLimitError && error.retryAfter === 45,
	);
	await assert.rejects(
		fetchMedia("http://cdn1.suno.ai/a.m4a", () => {}),
		/HTTPS/,
	);
});

test("waiting for a save listens for the completion event or an existing result", async (t) => {
	const listeners = new Set();
	const downloads = {
		onChanged: {
			addListener: (fn) => listeners.add(fn),
			removeListener: (fn) => listeners.delete(fn),
		},
		search: async () => [{ state: "complete" }],
	};
	await waitForDownload(7, downloads);
	assert.equal(listeners.size, 0);

	downloads.search = async () => [{ state: "in_progress" }];
	const pending = waitForDownload(8, downloads);
	assert.equal(listeners.size, 1);
	for (const fn of listeners)
		fn({
			id: 8,
			state: { current: "interrupted" },
			error: { current: "QUOTA" },
		});
	await assert.rejects(pending, /Saving failed: QUOTA/);
	assert.equal(listeners.size, 0);
});
