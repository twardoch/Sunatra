// this_file: chrome_extension/tests/bridge.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { downloadClipById, normalizeClipId } from "../bridge.mjs";
import { RateLimitError } from "../patience.mjs";

const id = "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA";

function deps(overrides = {}) {
	const saved = [];
	return {
		saved,
		license: async (clip) => ({
			token: "token",
			key: "key",
			iv: "iv",
			mediaUrl: `https://cdn1.suno.ai/${clip.id}.m4a`,
			title: "Étude",
			created_at: "2026-11-29T12:34:56.123Z",
		}),
		unwrapLicense: async () => ({
			key: new Uint8Array(16),
			iv: new Uint8Array(16),
		}),
		fetchMedia: async () => new Uint8Array([0, 0, 0, 0x20, 0x66, 0x74, 0x79, 0x70]),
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

test("a song ID downloads through the normal pipeline with metadata naming", async () => {
	const { saved, ...stubs } = deps();
	const result = await downloadClipById(id, { folder: "Suno" }, stubs);
	const filename =
		"261129123456 - Étude [aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa].m4a";
	assert.equal(result.id, id.toLowerCase());
	assert.equal(result.savedPath, `/Downloads/Suno/${filename}`);
	assert.equal(result.format, "m4a");
	assert.equal(result.title, "Étude");
	assert.deepEqual(saved, [
		{ mimeType: "audio/mp4", filename: `Suno/${filename}` },
	]);
});

test("mp3 output and missing metadata still produce a safe name", async () => {
	const { saved, ...stubs } = deps({
		license: async () => ({ key: "key", iv: "iv", mediaUrl: "https://x" }),
	});
	const result = await downloadClipById(id, { format: "mp3", folder: "" }, stubs);
	assert.equal(result.format, "mp3");
	assert.deepEqual(saved, [
		{
			mimeType: "audio/mpeg",
			filename: "000000000000 [aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa].mp3",
		},
	]);
});

test("invalid IDs and formats fail before licensing", async () => {
	assert.equal(normalizeClipId(` ${id} `), id.toLowerCase());
	assert.throws(() => normalizeClipId("not-a-clip"), /UUID/);
	let called = false;
	await assert.rejects(
		downloadClipById(id, { format: "flac" }, {
			license: async () => {
				called = true;
			},
		}),
		/original or mp3/,
	);
	assert.equal(called, false);
});

test("a rate-limited song waits, and a refused media file shares its pauses", async () => {
	const waits = [];
	let licenses = 0;
	let fetches = 0;
	const { saved, ...stubs } = deps({ wait: async (s) => waits.push(s) });
	const { license, fetchMedia } = stubs;
	stubs.license = async (clip) => {
		if (++licenses === 1) throw new RateLimitError("slow down");
		return license(clip);
	};
	stubs.fetchMedia = async (...args) => {
		if (++fetches === 1) throw new RateLimitError("slow down");
		return fetchMedia(...args);
	};
	await downloadClipById(id, {}, stubs);
	assert.deepEqual(waits, [30, 60]);
	assert.equal(licenses, 3);
	assert.equal(saved.length, 1);
});

test("a song that stays rate-limited gives up after one set of pauses", async () => {
	const waits = [];
	const announced = [];
	await assert.rejects(
		downloadClipById(id, {}, deps({
			wait: async (s) => waits.push(s),
			onWait: (s) => announced.push(s),
			license: async () => {
				throw new RateLimitError("slow down");
			},
		})),
		/slow down/,
	);
	assert.deepEqual(waits, [30, 60, 120]);
	assert.deepEqual(announced, waits);
});
