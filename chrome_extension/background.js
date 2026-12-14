// this_file: chrome_extension/background.js
chrome.sidePanel
	.setPanelBehavior({ openPanelOnActionClick: true })
	.catch(console.error);

chrome.runtime.onInstalled.addListener(() => {
	chrome.storage.local.remove("sunatra_state").catch(console.error);
});
