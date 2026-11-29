// this_file: chrome_extension/library-page.mjs
import { parseIndex, readSunoPage, scanLibrary } from "./library.mjs";
import { openSunoDownload } from "./download.mjs";

const byId = id => document.getElementById(id);
const scan = byId("scan");
const exportButton = byId("export");
const index = byId("index");
const missing = byId("missing");
const search = byId("search");
const status = byId("scan-status");
const tracks = byId("tracks");
const download = byId("download");
const downloadStatus = byId("download-status");

let library;
let localIds;
let scanning = false;
let selectedId;
let openingDownload = false;

function renderSelection() {
  const clip = library?.clips[selectedId];
  byId("selection").textContent = clip ? clip.title || "Untitled" : "Select a track";
  download.disabled = !clip || openingDownload;
  const link = byId("open-track");
  link.hidden = !clip;
  if (clip) link.href = `https://suno.com/song/${selectedId}`;
}

function render() {
  exportButton.disabled = !library || scanning;
  missing.disabled = !localIds;
  byId("index-status").textContent = localIds
    ? `Local index loaded · ${localIds.size} tracks`
    : "Export a local index in the Sunatra desktop app to check which tracks are on disk.";

  const query = search.value.trim().toLowerCase();
  const entries = Object.entries(library?.clips ?? {});
  const visible = entries.filter(([id, clip]) =>
    (!missing.checked || !localIds?.has(id)) &&
    [id, clip.title, clip.artist, clip.tags].some(value => value?.toLowerCase().includes(query)));
  const missingCount = localIds ? entries.filter(([id]) => !localIds.has(id)).length : null;
  if (selectedId && !visible.some(([id]) => id === selectedId)) selectedId = undefined;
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
  pick.type = "radio";
  pick.name = "track";
  pick.checked = selectedId === id;
  pick.addEventListener("change", () => {
    selectedId = id;
    if (!openingDownload) downloadStatus.hidden = true;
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
  const duration = Number.isFinite(clip.duration) ? Math.floor(clip.duration) : null;
  metadata.textContent = [
    clip.artist, duration === null ? null : `${Math.floor(duration / 60)}:${String(duration % 60).padStart(2, "0")}`,
    localIds && (localIds.has(id) ? "On disk" : "Missing"),
  ].filter(Boolean).join(" · ");
  label.append(title, metadata);
  pick.setAttribute("aria-label", title.textContent);
  row.append(pick, cover, label);
  item.append(row);
  return item;
}

scan.addEventListener("click", async () => {
  scanning = true;
  scan.disabled = true;
  render();
  try {
    await navigator.locks.request("sunatra-library-scan", { ifAvailable: true }, async lock => {
      if (!lock) throw new Error("A library scan is already running in another Sunatra tab.");
      const sunoTabs = await chrome.tabs.query({ currentWindow: true, url: "https://suno.com/*" });
      const libraries = sunoTabs.filter(tab => tab.url && ["/me", "/library"].includes(new URL(tab.url).pathname));
      const suno = libraries.find(tab => tab.active) ?? libraries[0];
      if (!suno) throw new Error("Open your signed-in Suno Library in this window, then try again.");
      const deviceId = crypto.randomUUID();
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
    scan.disabled = false;
    render();
  }
});

download.addEventListener("click", async () => {
  openingDownload = true;
  renderSelection();
  downloadStatus.hidden = false;
  downloadStatus.textContent = "Opening the selected track’s download options in Suno…";
  try {
    const opened = await openSunoDownload(selectedId);
    downloadStatus.textContent = opened === "download"
      ? "Choose a format and review any credit confirmation in Suno."
      : opened === "actions"
        ? "Choose Download in the Suno menu and review any credit confirmation."
        : "The track is open in Suno. Choose More Actions (…) → Download.";
  } catch {
    downloadStatus.textContent = "Could not open the download options. Try again with your Suno Library open.";
  } finally {
    openingDownload = false;
    renderSelection();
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

try {
  const saved = await chrome.storage.local.get(["library", "localIndex"]);
  library = saved.library;
  if (saved.localIndex) localIds = new Set(saved.localIndex);
  if (library) status.textContent = `Saved scan · ${Object.keys(library.clips).length} songs`;
} catch {
  status.textContent = "Could not read saved Sunatra data. Reload the extension page and try again.";
}
render();
