// this_file: chrome_extension/tests/bridge.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { downloadClipById, normalizeClipId } from "../bridge.mjs";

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
