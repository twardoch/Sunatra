// this_file: chrome_extension/tests/crypto.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { decryptMedia, sniffExtension, unwrapLicense } from "../crypto.mjs";

const clip = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const encoder = new TextEncoder();

async function kek(secret) {
	return crypto.subtle.importKey(
		"raw",
		await crypto.subtle.digest("SHA-256", encoder.encode(secret)),
		{ name: "AES-GCM" },
		false,
		["encrypt"],
	);
}

async function wrap(secret, bytes, aad = clip) {
	const nonce = crypto.getRandomValues(new Uint8Array(12));
	const sealed = new Uint8Array(
		await crypto.subtle.encrypt(
			{ name: "AES-GCM", iv: nonce, additionalData: encoder.encode(aad) },
			await kek(secret),
			bytes,
		),
	);
	return Buffer.from(new Uint8Array([...nonce, ...sealed])).toString("base64");
}

test("a license unwraps under the access token that signed it", async () => {
	const key = crypto.getRandomValues(new Uint8Array(16));
	const iv = crypto.getRandomValues(new Uint8Array(16));
	const license = {
		key: await wrap("token", key),
		iv: await wrap("token", iv),
	};
	const opened = await unwrapLicense(license, clip, ["token"]);
	assert.deepEqual([...opened.key], [...key]);
	assert.deepEqual([...opened.iv], [...iv]);
});

test("the glt token is tried when the access token does not fit", async () => {
	const key = crypto.getRandomValues(new Uint8Array(16));
	const iv = crypto.getRandomValues(new Uint8Array(16));
	const license = { key: await wrap("glt", key), iv: await wrap("glt", iv) };
	const opened = await unwrapLicense(license, clip, [
		"stale-token",
		"glt",
		"glt",
	]);
	assert.deepEqual([...opened.key], [...key]);
});

test("a wrong secret, wrong clip or missing fields fail cleanly", async () => {
	const license = {
		key: await wrap("token", crypto.getRandomValues(new Uint8Array(16))),
		iv: await wrap("token", crypto.getRandomValues(new Uint8Array(16))),
	};
	await assert.rejects(
		unwrapLicense(license, clip, ["other"]),
		/Could not unwrap/,
	);
	await assert.rejects(
		unwrapLicense(license, "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", ["token"]),
		/Could not unwrap/,
	);
	await assert.rejects(
		unwrapLicense({ key: license.key }, clip, ["token"]),
		/did not contain key\/iv/,
	);
});

test("AES-128-CTR decryption restores the encrypted media", async () => {
	const key = crypto.getRandomValues(new Uint8Array(16));
	const iv = crypto.getRandomValues(new Uint8Array(16));
	const plain = crypto.getRandomValues(new Uint8Array(4096));
	const ctr = await crypto.subtle.importKey(
		"raw",
		key,
		{ name: "AES-CTR" },
		false,
		["encrypt"],
	);
	const ciphertext = await crypto.subtle.encrypt(
		{ name: "AES-CTR", counter: iv, length: 128 },
		ctr,
		plain,
	);
	assert.deepEqual([...(await decryptMedia(ciphertext, key, iv))], [...plain]);
});

test("the container is recognised from its own first bytes", () => {
	assert.equal(
		sniffExtension(new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 0])),
		"webm",
	);
	assert.equal(
		sniffExtension(new Uint8Array([0, 0, 0, 0x20, 0x66, 0x74, 0x79, 0x70])),
		"m4a",
	);
	assert.equal(sniffExtension(new Uint8Array([0x49, 0x44, 0x33, 3])), "mp3");
	assert.equal(sniffExtension(new Uint8Array([0xff, 0xfb, 0x90])), "mp3");
	assert.equal(sniffExtension(new Uint8Array([0x4f, 0x67, 0x67, 0x53])), "ogg");
	assert.equal(sniffExtension(new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8])), "bin");
	assert.equal(sniffExtension(new Uint8Array(0)), "bin");
});
