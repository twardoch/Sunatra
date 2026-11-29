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

test("only repeated titles receive an id suffix", () => {
  const one = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  const two = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
  const stems = batchStems([
    { id: one, title: "Same" }, { id: two, title: "Same" },
    { id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", title: "Other" },
  ]);
  assert.equal(stems.get(one), "Same [aaaaaaaa]");
  assert.equal(stems.get(two), "Same [bbbbbbbb]");
  assert.equal(stems.get("cccccccc-cccc-4ccc-8ccc-cccccccccccc"), "Other");
});

test("a missing title falls back to the clip id", () => {
  const id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  assert.equal(batchStems([{ id }]).get(id), id);
});
