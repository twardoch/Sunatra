// this_file: chrome_extension/download.mjs

export async function openSunoDownload(clipId) {
  if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(clipId)) {
    throw new Error("Invalid Suno clip ID.");
  }
  const url = `https://suno.com/song/${clipId}`;
  const [existing] = await chrome.tabs.query({ currentWindow: true, url });
  const tab = existing
    ? await chrome.tabs.update(existing.id, { active: true })
    : await chrome.tabs.create({ url });

  for (let attempt = 0; attempt < 60; attempt++) {
    if (attempt) await new Promise(resolve => setTimeout(resolve, 250));
    const current = await chrome.tabs.get(tab.id);
    if (current.status !== "complete") continue;
    if (current.url !== url) return "song";
    const [result] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: showDownloadMenu,
      args: [clipId],
    });
    return result?.result ?? "song";
  }
  return "song";
}

export async function showDownloadMenu(clipId) {
  const expected = `https://suno.com/song/${clipId}`;
  const visible = element => element.getClientRects().length;

  for (let attempt = 0; attempt < 24; attempt++) {
    if (location.origin + location.pathname !== expected) return "song";
    const menus = [...document.querySelectorAll('#main-container button[data-context-menu-trigger][aria-haspopup="menu"]')]
      .filter(button => !button.disabled && visible(button));
    if (menus.length === 1) {
      const [more] = menus;
      if (more.getAttribute("aria-expanded") === "true") {
        const menu = document.getElementById(more.getAttribute("aria-controls"));
        const openMenus = menu ? [menu] : [...document.querySelectorAll('[role="menu"]')].filter(visible);
        if (openMenus.length !== 1) return "actions";
        const download = [...openMenus[0].querySelectorAll('[role="menuitem"]')].find(item =>
          visible(item) && item.getAttribute("aria-disabled") !== "true" &&
          (item.getAttribute("aria-label") ?? item.textContent).trim().toLowerCase() === "download");

        // A submenu can expose formats. Never click a download command or a format.
        if (!download) return "actions";
        download.focus();
        if (download.getAttribute("aria-haspopup") !== "menu") return "actions";
        if (download.getAttribute("aria-expanded") !== "true") {
          const key = document.dir === "rtl" ? "ArrowLeft" : "ArrowRight";
          download.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
          await new Promise(resolve => setTimeout(resolve, 180));
        }
        return download.getAttribute("aria-expanded") === "true" ? "download" : "actions";
      }
      more.click();
    }
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  return "song";
}
