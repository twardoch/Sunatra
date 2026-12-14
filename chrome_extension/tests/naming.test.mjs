// this_file: chrome_extension/tests/naming.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { batchStems, safeFolder, safeName } from "../naming.mjs";

test("Windows-reserved characters, tilde and invisible marks are removed", () => {
	assert.equal(safeName('a<b>c:d"e/f\\g|h?i*j~k', "fallback"), "abcdefghijk");
	assert.equal(safeName("شب\u200cهای تهران", "fallback"), "شب های تهران");
	assert.equal(safeName("  .dots.  ", "fallback"), "dots");
	assert.equal(safeName("\u200b\u200d", "fallback"), "fallback");
});

test("names are cut at 120 characters and Windows device names get an underscore", () => {
	assert.equal(safeName("x".repeat(200), "fallback").length, 120);
	assert.equal(safeName("CON", "fallback"), "CON_");
	assert.equal(safeName("con", "fallback"), "con_");
	assert.equal(safeName("", ""), "");
});

test("a folder keeps its parts and drops dot segments", () => {
	assert.equal(safeFolder("Sunatra/Suno"), "Sunatra/Suno");
	assert.equal(safeFolder("a//./b/../c"), "a/b/c");
	assert.equal(safeFolder(""), "");
	assert.equal(safeFolder("Suno*"), "Suno");
});

test("each name uses the UTC creation time, sanitized title and full lowercase ID", () => {
	const one = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
	const two = "AAAAAAAA-BBBB-4BBB-8BBB-BBBBBBBBBBBB";
	const clip = {
		id: one,
		title: "Same?",
		created_at: "2026-11-30T01:02:03.456+02:00",
	};
	const stems = batchStems([clip, { ...clip, id: two }]);
	assert.equal(stems.get(one), `261129230203 - Same [${one}]`);
	assert.equal(stems.get(two), `261129230203 - Same [${two.toLowerCase()}]`);
	assert.equal(stems.get(one), batchStems([clip]).get(one));
});

test("missing titles are omitted and unknown creation times are explicit", () => {
	const id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
	assert.equal(batchStems([{ id }]).get(id), `000000000000 [${id}]`);
	const invalidDates = [
		"invalid",
		"2026-02-30T08:09:10Z",
		"2026-03-01T24:09:10Z",
	];
	for (const created_at of invalidDates) {
		assert.equal(
			batchStems([{ id, title: "A", created_at }]).get(id),
			`000000000000 - A [${id}]`,
		);
	}
	const clip = { id, title: "?", created_at: "2026-01-02T08:09:10" };
	assert.equal(batchStems([clip]).get(id), `260102080910 [${id}]`);
});

test("multibyte names leave space for an extension and Chrome's copy suffix", () => {
	const id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
	const clip = {
		id,
		title: "é🎼".repeat(70),
		created_at: "2026-01-02T03:04:05Z",
	};
	const stem = batchStems([clip]).get(id);
	assert.equal(stem, `260102030405 - ${"é🎼".repeat(25)}é [${id}]`);
	assert.ok(Buffer.byteLength(`${stem} (999).m4a`.normalize("NFD")) <= 255);
});
