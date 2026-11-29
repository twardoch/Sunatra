// this_file: chrome_extension/tests/download.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { openSunoDownload, showDownloadMenu } from "../download.mjs";

const clip = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const url = `https://suno.com/song/${clip}`;

test("a download action opens the selected song and prepares Suno's menu", async t => {
  globalThis.chrome = {
    tabs: {
      query: t.mock.fn(async () => []),
      create: t.mock.fn(async () => ({ id: 10 })),
      get: t.mock.fn(async () => ({ status: "complete", url: `${url}?source=library` })),
    },
    scripting: { executeScript: t.mock.fn(async () => [{ result: "actions" }]) },
  };
  t.after(() => { delete globalThis.chrome; });

  await assert.rejects(openSunoDownload("../me"), /Invalid Suno clip ID/);
  assert.equal(await openSunoDownload(clip), "actions");
  assert.deepEqual(chrome.tabs.create.mock.calls[0].arguments, [{ url }]);
  assert.deepEqual(chrome.scripting.executeScript.mock.calls[0].arguments, [{
    target: { tabId: 10 }, func: showDownloadMenu, args: [clip],
  }]);
});

test("an exact track in the open Library uses its menu without creating a tab", async t => {
  globalThis.chrome = {
    tabs: {
      query: async () => [{ id: 5, url: "https://suno.com/me?from=sidebar" }],
      update: t.mock.fn(async () => ({ id: 5 })),
      create: t.mock.fn(),
    },
    scripting: { executeScript: t.mock.fn(async () => [{ result: "download" }]) },
  };
  t.after(() => { delete globalThis.chrome; });

  assert.equal(await openSunoDownload(clip), "download");
  assert.equal(chrome.tabs.create.mock.callCount(), 0);
  assert.deepEqual(chrome.scripting.executeScript.mock.calls[0].arguments[0].target, { tabId: 5 });
});

test("preparing the official menu focuses Download and leaves the command unclicked", async t => {
  globalThis.location = new URL("https://suno.com/me");
  globalThis.MouseEvent = Event;
  let expanded = false;
  const more = {
    getClientRects: () => [{}],
    getAttribute: name => name === "aria-expanded" ? String(expanded) : null,
    dispatchEvent: t.mock.fn(event => { expanded = event.type === "mousedown"; }),
    click: t.mock.fn(),
  };
  const action = {
    textContent: "Download",
    getClientRects: () => [{}],
    getAttribute: () => null,
    focus: t.mock.fn(),
    click: t.mock.fn(),
  };
  const format = { ...action, textContent: "Download MP3", focus: t.mock.fn(), click: t.mock.fn() };
  const row = { getClientRects: () => [{}], querySelectorAll: () => [more] };
  globalThis.document = {
    getElementById: () => ({ querySelectorAll: () => [format, action] }),
    querySelectorAll: selector => selector.includes(clip)
      ? [{ closest: () => row }, { closest: () => row }]
      : [],
  };
  t.after(() => {
    delete globalThis.document;
    delete globalThis.location;
    delete globalThis.MouseEvent;
  });

  assert.equal(await showDownloadMenu("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"), "song");
  assert.equal(await showDownloadMenu(clip), "actions");
  assert.equal(more.dispatchEvent.mock.callCount(), 1);
  assert.equal(more.click.mock.callCount(), 0);
  assert.equal(action.focus.mock.callCount(), 1);
  assert.equal(action.click.mock.callCount(), 0);
  assert.equal(format.focus.mock.callCount(), 0);
  assert.equal(format.click.mock.callCount(), 0);
});
