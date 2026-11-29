// this_file: chrome_extension/library-page.mjs
import { parseIndex, readSunoPage, scanLibrary } from "./library.mjs";
import { openSunoDownload } from "./download.mjs";
import { fetchLicense } from "./suno-tab.mjs";
import { decryptMedia, sniffExtension, unwrapLicense } from "./crypto.mjs";
import { encodeMp3 } from "./audio.mjs";
import { fetchMedia, runBatch, safeFolder, saveFile } from "./transfer.mjs";

const byId = id => document.getElementById(id);
const scan = byId("scan");
const exportButton = byId("export");
const index = byId("index");
const missing = byId("missing");
const selectAll = byId("select-all");
const search = byId("search");
const status = byId("scan-status");
const tracks = byId("tracks");
const download = byId("download");
const downloadStatus = byId("download-status");
const format = byId("format");
const folder = byId("folder");
const jobs = byId("jobs");
const summary = byId("summary");

let library;
let localIds;
let scanning = false;
let busy = false;
let batch;
let lastPicked;
const selected = new Set();

const sunoLibraryTabs = () => chrome.tabs.query({ currentWindow: true, url: "https://suno.com/*" })
  .then(tabs => tabs.filter(tab => tab.url && ["/me", "/library"].includes(new URL(tab.url).pathname)));

function seconds(value) {
  const total = Number(value);
  if (!Number.isFinite(total) || total < 0) return null;
  return total;
}

function duration(value) {
  const total = seconds(value);
  if (total === null) return "";
  const [m, s] = [Math.floor(total / 60), Math.floor(total % 60)];
  return `${m}:${String(s).padStart(2, "0")}`;
}

function visibleClips() {
  const query = search.value.trim().toLowerCase();
  return Object.entries(library?.clips ?? {}).filter(([id, clip]) =>
    (!missing.checked || !localIds?.has(id)) &&
    [id, clip.title, clip.artist, clip.tags].some(value => value?.toLowerCase().includes(query)));
}

function renderSelection() {
  const visible = visibleClips();
  const picked = visible.filter(([id]) => selected.has(id));
  const total = picked.reduce((sum, [, clip]) => sum + (seconds(clip.duration) ?? 0), 0);
  const all = visible.length > 0 && picked.length === visible.length;
  selectAll.checked = all;
  selectAll.indeterminate = picked.length > 0 && !all;
  selectAll.disabled = busy || !visible.length;

  const clip = lastPicked && selected.has(lastPicked) ? library?.clips[lastPicked] : undefined;
  byId("selection").textContent = picked.length
    ? `${picked.length === 1 ? clip?.title || "1 track" : `${picked.length} tracks`}${picked.length > 1 ? ` · ${duration(total)}` : ""}`
    : visible.length ? "Select tracks" : "No tracks";
  download.disabled = busy || !picked.length;
  download.textContent = busy && batch
    ? `Downloading ${Math.min(batch.finished + 1, batch.total)}/${batch.total}`
    : picked.length ? `Download ${picked.length}` : "Download";
  const open = byId("open-track");
  open.disabled = busy || !clip;
}

function render() {
  exportButton.disabled = !library || scanning || busy;
  missing.disabled = !localIds;
  format.disabled = busy;
  folder.disabled = busy;
  scan.disabled = scanning || busy;
  search.disabled = scanning;
  byId("index-status").textContent = localIds
    ? `Local index loaded · ${localIds.size} tracks`
    : "Export a local index in the Sunatra desktop app to check which tracks are on disk.";

  const entries = Object.entries(library?.clips ?? {});
  const visible = visibleClips();
  const missingCount = localIds ? entries.filter(([id]) => !localIds.has(id)).length : null;
  for (const id of [...selected]) if (!entries.some(([known]) => known === id)) selected.delete(id);
  byId("count").textContent = library
    ? `${visible.length} of ${entries.length} songs${missingCount === null ? "" : ` · ${missingCount} missing from local index`}`
    : "Your scanned songs will appear here.";
  const fragment = document.createDocumentFragment();
  for (const entry of visible) fragment.append(songRow(entry));
  tracks.replaceChildren(fragment);
  renderSelection();
}

function songRow([id, clip]) {
  const item = document.createElement("li");
  item.className = "track";
  const row = document.createElement("label");
  const pick = document.createElement("input");
  pick.type = "checkbox";
  pick.checked = selected.has(id);
  pick.disabled = busy;
  pick.addEventListener("change", () => {
    if (pick.checked) {
      selected.add(id);
      lastPicked = id;
    } else {
      selected.delete(id);
    }
    if (!busy) downloadStatus.hidden = true;
    renderSelection();
  });
  const cover = document.createElement(clip.cover_url ? "img" : "span");
  cover.className = "cover";
  if (clip.cover_url) {
    cover.alt = "";
    cover.loading = "lazy";
    cover.referrerPolicy = "no-referrer";
    cover.src = clip.cover_url;
  }
  const label = document.createElement("div");
  const title = document.createElement("strong");
  title.className = "track-title";
  title.dir = "auto";
  title.textContent = clip.title || "Untitled";
  const metadata = document.createElement("div");
  metadata.className = "track-meta";
  metadata.dir = "auto";
  metadata.textContent = [
    clip.artist, duration(clip.duration) || null,
    localIds && (localIds.has(id) ? "On disk" : "Missing"),
  ].filter(Boolean).join(" · ");
  label.append(title, metadata);
  pick.setAttribute("aria-label", title.textContent);
  row.append(pick, cover, label);
  item.append(row);
  return item;
}

async function withSunoTab(task) {
  const tabs = await sunoLibraryTabs();
  const suno = tabs.find(tab => !tab.discarded);
  if (!suno) throw new Error("Open your signed-in Suno Library in this window, then try again.");
  return task(suno);
}

const deviceId = crypto.randomUUID();

async function license(clip) {
  const result = await withSunoTab(async suno => {
    const [injection] = await chrome.scripting.executeScript({
      target: { tabId: suno.id }, world: "MAIN", func: fetchLicense, args: [clip.id, deviceId],
    }).catch(() => {
      throw new Error("Could not reach the Suno tab. Reopen your Suno Library and try again.");
    });
    return injection?.result;
  });
  if (!result) throw new Error("The Suno tab did not answer. Reload it and try again.");
  if (result.error) throw new Error(result.error);
  return result;
}

function addJob(clip) {
  const item = document.createElement("li");
  item.className = "job";
  const title = document.createElement("span");
  title.className = "job-title";
  title.dir = "auto";
  title.textContent = clip.title || clip.id;
  const line = document.createElement("span");
  line.className = "job-status";
  line.textContent = "Waiting…";
  const bar = document.createElement("span");
  bar.className = "meter";
  bar.hidden = true;
  item.append(title, line, bar);
  jobs.append(item);
  jobs.scrollTop = jobs.scrollHeight;
  const settle = (className, message) => {
    item.classList.remove("active");
    item.classList.add(className);
    bar.hidden = true;
    line.textContent = message;
  };
  return {
    status(message) {
      item.classList.add("active");
      line.textContent = message;
    },
    note(message) {
      item.dataset.note = message;
    },
    progress(fraction) {
      bar.hidden = false;
      bar.classList.toggle("indeterminate", fraction == null);
      if (fraction != null) bar.style.setProperty("--p", fraction);
    },
    done(message) {
      settle("done", item.dataset.note ? `${item.dataset.note}. ${message}` : message);
    },
    fail(message) {
      settle("failed", message);
    },
  };
}

async function downloadSelected() {
  // The catalogue key is authoritative; a stored clip may predate the id field.
  const clips = visibleClips()
    .filter(([id]) => selected.has(id))
    .map(([id, clip]) => ({ ...clip, id }));
  if (!clips.length || busy) return;

  busy = true;
  batch = { total: clips.length, finished: 0 };
  jobs.replaceChildren();
  summary.hidden = true;
  downloadStatus.hidden = false;
  downloadStatus.textContent = "Licensing and saving through your signed-in Suno tab. This does not spend download credits.";
  render();

  let outcome;
  try {
    outcome = await runBatch(clips, { format: format.value, folder: folder.value }, {
      license, fetchMedia, decrypt: decryptMedia, sniffExtension, encodeMp3,
      unwrapLicense, save: saveFile,
    }, {
      begin: clip => addJob(clip),
      settled: () => {
        batch.finished++;
        renderSelection();
      },
    });
  } finally {
    busy = false;
    const { saved = [], failed = [] } = outcome ?? {};
    for (const { clip } of saved) selected.delete(clip.id);
    for (const { clip } of failed) selected.add(clip.id);
    batch = null;
    summary.hidden = false;
    summary.classList.toggle("has-failures", failed.length > 0);
    summary.textContent = failed.length
      ? `Saved ${saved.length} of ${clips.length}. ${failed.length} failed and stay selected; the reason is under each song.`
      : `Saved ${saved.length} song${saved.length === 1 ? "" : "s"}.`;
    downloadStatus.textContent = `Folder: Downloads/${safeFolder(folder.value) || ""}. No download credits were spent.`;
    render();
  }
}

scan.addEventListener("click", async () => {
  scanning = true;
  render();
  try {
    await navigator.locks.request("sunatra-library-scan", { ifAvailable: true }, async lock => {
      if (!lock) throw new Error("A library scan is already running in another Sunatra tab.");
      const suno = await withSunoTab(async tab => {
        const libraries = await sunoLibraryTabs();
        return libraries.find(candidate => candidate.active) ?? tab;
      });
      status.textContent = "Reading the first page from Suno…";
      const completed = await scanLibrary(async cursor => {
        if (cursor !== null) await new Promise(resolve => setTimeout(resolve, 500));
        const [injection] = await chrome.scripting.executeScript({
          target: { tabId: suno.id },
          world: "MAIN",
          func: readSunoPage,
          args: [cursor, deviceId],
        }).catch(() => {
          throw new Error("Could not reach the Suno tab. Reopen your Suno Library and try again.");
        });
        return injection?.result;
      }, (page, count) => {
        status.textContent = `Scanning · page ${page} · ${count} unique songs`;
      });
      await chrome.storage.local.set({ library: completed });
      library = completed;
      status.textContent = `Scan complete · ${Object.keys(library.clips).length} songs`;
    });
  } catch (error) {
    status.textContent = `Scan failed. ${error.message}${library ? " Your previous completed export is still available." : ""}`;
  } finally {
    scanning = false;
    render();
  }
});

byId("open-track").addEventListener("click", async () => {
  if (!lastPicked) return;
  downloadStatus.hidden = false;
  downloadStatus.textContent = "Opening the selected track’s official download options in Suno…";
  try {
    const opened = await openSunoDownload(lastPicked);
    downloadStatus.textContent = opened === "download"
      ? "That is Suno’s own Download flow. Choosing a format there spends download credits."
      : opened === "actions"
        ? "Choose Download in the Suno menu. Choosing a format there spends download credits."
        : "The track is open in Suno. Choose More Actions (…) → Download.";
  } catch {
    downloadStatus.textContent = "Could not open the track. Try again with your Suno Library open.";
  }
});

index.addEventListener("change", async () => {
  const [file] = index.files;
  index.value = "";
  if (!file) return;
  index.disabled = true;
  try {
    const ids = parseIndex(JSON.parse(await file.text()));
    await chrome.storage.local.set({ localIndex: ids });
    localIds = new Set(ids);
    render();
  } catch {
    byId("index-status").textContent = "Could not import this local index. Choose the JSON exported by the Sunatra desktop app.";
  } finally {
    index.disabled = false;
  }
});

exportButton.addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(library, null, 2)], {
    type: "application/json;charset=utf-8",
  }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `sunatra-library-${library.exported_at.slice(0, 10)}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
});

search.addEventListener("input", render);
missing.addEventListener("change", render);
selectAll.addEventListener("change", () => {
  for (const [id] of visibleClips()) {
    if (selectAll.checked) selected.add(id);
    else selected.delete(id);
  }
  renderSelection();
});
download.addEventListener("click", downloadSelected);

format.addEventListener("change", () => chrome.storage.local.set({ format: format.value }).catch(() => {}));
folder.addEventListener("change", () => chrome.storage.local.set({ folder: folder.value }).catch(() => {}));

try {
  const saved = await chrome.storage.local.get(["library", "localIndex", "format", "folder"]);
  library = saved.library;
  if (saved.localIndex) localIds = new Set(saved.localIndex);
  if (saved.format === "mp3") format.value = "mp3";
  if (typeof saved.folder === "string" && saved.folder) folder.value = saved.folder;
  if (library) status.textContent = `Saved scan · ${Object.keys(library.clips).length} songs`;
} catch {
  status.textContent = "Could not read saved Sunatra data. Reload the extension page and try again.";
}
render();
