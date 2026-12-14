// this_file: chrome_extension/download.mjs

export async function openSunoDownload(clipId) {
	if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(clipId)) {
		throw new Error("Invalid Suno clip ID.");
	}
	clipId = clipId.toLowerCase();
	const show = async (tabId) => {
		const [result] = await chrome.scripting.executeScript({
			target: { tabId },
			func: showDownloadMenu,
			args: [clipId],
		});
		return result?.result ?? "song";
	};
	const tabs = await chrome.tabs.query({
		currentWindow: true,
		url: "https://suno.com/*",
	});
	const libraries = tabs.filter(
		(tab) => tab.url && ["/me", "/library"].includes(new URL(tab.url).pathname),
	);
	const library = libraries.find((tab) => tab.active) ?? libraries[0];
	if (library) {
		try {
			await chrome.tabs.update(library.id, { active: true });
			const opened = await show(library.id);
			if (opened !== "song") return opened;
		} catch {
			// The user may have closed or navigated away from the Library tab.
		}
	}
	const url = `https://suno.com/song/${clipId}`;
	const existing = tabs.find((tab) => tab.url === url);
	const tab = existing
		? await chrome.tabs.update(existing.id, { active: true })
		: await chrome.tabs.create({ url });

	for (let attempt = 0; attempt < 60; attempt++) {
		if (attempt) await new Promise((resolve) => setTimeout(resolve, 250));
		const current = await chrome.tabs.get(tab.id);
		if (
			current.status === "complete" &&
			current.url?.split(/[?#]/, 1)[0] === url
		) {
			return show(tab.id);
		}
	}
	return "song";
}

export async function showDownloadMenu(clipId) {
	const path = `/song/${clipId}`;
	const isLibrary = ["/me", "/library"].includes(location.pathname);
	if (
		location.origin !== "https://suno.com" ||
		(!isLibrary && location.pathname !== path)
	)
		return "song";
	const visible = (element) => element.getClientRects().length;
	const route = location.pathname;
	const rows = isLibrary
		? [
				...new Set(
					[
						...document.querySelectorAll(
							`a[href="${path}"], a[href="https://suno.com${path}"]`,
						),
					]
						.map((link) => link.closest("[data-clip-status]"))
						.filter((row) => row && visible(row)),
				),
			]
		: [];
	if (isLibrary && rows.length !== 1) return "song";

	for (let attempt = 0; attempt < 24; attempt++) {
		if (location.pathname !== route) return "song";
		const scope = isLibrary
			? rows[0]
			: document.querySelector("#main-container");
		const menus = [
			...(scope?.querySelectorAll(
				'button[data-context-menu-trigger][aria-haspopup="menu"]',
			) ?? []),
		].filter((button) => !button.disabled && visible(button));
		if (menus.length === 1) {
			const [more] = menus;
			if (more.getAttribute("aria-expanded") === "true") {
				const menu = document.getElementById(
					more.getAttribute("aria-controls"),
				);
				const openMenus = menu
					? [menu]
					: [...document.querySelectorAll('[role="menu"]')].filter(visible);
				if (openMenus.length !== 1) return "actions";
				const download = [
					...openMenus[0].querySelectorAll('[role="menuitem"]'),
				].find(
					(item) =>
						visible(item) &&
						item.getAttribute("aria-disabled") !== "true" &&
						(item.getAttribute("aria-label") ?? item.textContent)
							.trim()
							.toLowerCase() === "download",
				);

				// A submenu can expose formats. Never click a download command or a format.
				if (!download) return "actions";
				download.focus();
				if (download.getAttribute("aria-haspopup") !== "menu") return "actions";
				if (download.getAttribute("aria-expanded") !== "true") {
					const key = document.dir === "rtl" ? "ArrowLeft" : "ArrowRight";
					download.dispatchEvent(
						new KeyboardEvent("keydown", {
							key,
							bubbles: true,
							cancelable: true,
						}),
					);
					await new Promise((resolve) => setTimeout(resolve, 180));
				}
				return download.getAttribute("aria-expanded") === "true"
					? "download"
					: "actions";
			}
			// Suno's closed menu trigger listens for mousedown.
			more.dispatchEvent(
				new MouseEvent("mousedown", {
					bubbles: true,
					cancelable: true,
					button: 0,
				}),
			);
			await new Promise((resolve) => setTimeout(resolve, 0));
			if (more.getAttribute("aria-expanded") !== "true") more.click();
		}
		await new Promise((resolve) => setTimeout(resolve, 250));
	}
	return "song";
}
