// this_file: chrome_extension/transfer.mjs
/**
 * The per-song download pipeline and its batch runner.
 *
 * License (in the Suno tab) -> encrypted file (HTTPS, no cookies) -> decrypt
 * -> optional MP3 -> save through chrome.downloads. Suno's own Download flow
 * spends download credits; this path licenses the stream like the web player
 * and does not.
 *
 * The caller injects the platform pieces (`license`, `fetchMedia`, `decrypt`,
 * `encodeMp3`, `save`) so the runner can be exercised off-browser.
 */

import { batchStems, safeFolder, safeName } from "./naming.mjs";
import { patiently, pauseMessage, RateLimitError } from "./patience.mjs";

export async function fetchMedia(url, onProgress) {
	if (new URL(url).protocol !== "https:")
		throw new Error("Expected an HTTPS media URL");
	const response = await fetch(url, { credentials: "omit", cache: "no-store" });
	if (response.status === 429)
		throw new RateLimitError(
			"The media server rate-limited the download. Wait before trying again.",
			response.headers.get("retry-after"),
		);
	if (!response.ok)
		throw new Error(`The media server returned HTTP ${response.status}`);
	const type = (response.headers.get("content-type") ?? "").toLowerCase();
	if (
		["text/html", "application/json", "text/plain"].some((entry) =>
			type.includes(entry),
		)
	) {
		throw new Error(`The media server returned ${type}, not a media file`);
	}
	const total = Number(response.headers.get("content-length")) || 0;
	const reader = response.body.getReader();
	const chunks = [];
	let received = 0;
	for (;;) {
		const { done, value } = await reader.read();
		if (done) break;
		chunks.push(value);
		received += value.length;
		if (total) onProgress(received / total);
	}
	if (!received) throw new Error("The media server returned an empty file");
	if (total && received !== total)
		throw new Error(`Truncated download: ${received}/${total} bytes`);
	const data = new Uint8Array(received);
	let offset = 0;
	for (const chunk of chunks) {
		data.set(chunk, offset);
		offset += chunk.length;
	}
	return data;
}

/** Resolve once Chrome reports the download finished, not when it is queued. */
export function waitForDownload(downloadId, downloads = chrome.downloads) {
	return new Promise((resolve, reject) => {
		const finish = (state, error) => {
			downloads.onChanged.removeListener(listener);
			if (state === "complete") resolve();
			else reject(new Error(`Saving failed: ${error || "interrupted"}`));
		};
		const listener = (delta) => {
			if (delta.id !== downloadId) return;
			const state = delta.state?.current;
			if (state === "complete" || state === "interrupted")
				finish(state, delta.error?.current);
		};
		downloads.onChanged.addListener(listener);
		// It may already have finished before the listener was attached.
		downloads.search({ id: downloadId }).then(([item]) => {
			if (item?.state === "complete" || item?.state === "interrupted")
				finish(item.state, item.error);
		});
	});
}

/** Save bytes without a dialog; returns the path Chrome actually used. */
export async function saveFile(
	bytes,
	mimeType,
	filename,
	downloads = chrome.downloads,
) {
	const url = URL.createObjectURL(new Blob([bytes], { type: mimeType }));
	try {
		const downloadId = await downloads.download({
			url,
			filename,
			conflictAction: "uniquify",
			saveAs: false,
		});
		await waitForDownload(downloadId, downloads);
		const [item] = await downloads.search({ id: downloadId });
		return item?.filename || filename;
	} finally {
		URL.revokeObjectURL(url);
	}
}

const MIME = {
	webm: "audio/webm",
	m4a: "audio/mp4",
	mp3: "audio/mpeg",
	ogg: "audio/ogg",
	bin: "application/octet-stream",
};

/** License -> download -> decrypt -> (MP3) -> save, for one song. */
export async function processClip(clip, { format, folder, stem }, job, deps) {
	job.status?.("Requesting license…");
	const license = await deps.license(clip);
	const { key, iv } = await deps.unwrapLicense(license, clip.id, [
		license.token,
		license.glt,
	]);

	job.status?.("Downloading…");
	const ciphertext = await deps.fetchMedia(license.mediaUrl, (fraction) =>
		job.progress?.(fraction),
	);

	job.status?.("Decrypting…");
	job.progress?.(null);
	const plaintext = await deps.decrypt(ciphertext, key, iv);
	const ext = deps.sniffExtension(plaintext);

	let bytes = plaintext;
	let fileExt = ext;
	if (format === "mp3") {
		job.status?.("Converting to MP3…");
		bytes = await deps.encodeMp3(plaintext, {
			kbps: 320,
			title: clip.title || undefined,
			onProgress: (fraction) => job.progress?.(fraction),
		});
		fileExt = "mp3";
	} else if (ext === "bin") {
		job.note?.("Unrecognised audio format; saved as .bin");
	}

	job.status?.("Saving…");
	const filename = `${folder ? `${folder}/` : ""}${stem}.${fileExt}`;
	const savedPath = await deps.save(
		bytes,
		MIME[fileExt] ?? "application/octet-stream",
		filename,
	);
	return { savedPath, format: fileExt, bytes: bytes.length };
}

/**
 * Download the given clips one at a time. A failure names its cause and the
 * batch carries on. A rate limit pauses the batch and retries the same song
 * with a fresh license; if Suno still refuses after the last pause, the
 * remaining songs fail without being requested. `begin(clip)` may return the job hooks used above;
 * `saved(clip)` runs after each success and `settled(clip)` after every song.
 */
export async function runBatch(clips, options, deps, hooks = {}) {
	const folder = safeFolder(options.folder ?? "");
	const stems = batchStems(clips);
	const saved = [];
	const failed = [];
	let refused = false;
	for (const [index, clip] of clips.entries()) {
		const job = hooks.begin?.(clip, index) ?? { status() {}, progress() {} };
		try {
			if (refused)
				throw new Error("Not started, because Suno is still rate-limiting.");
			const result = await patiently(
				() =>
					processClip(
						clip,
						{ ...options, folder, stem: stems.get(clip.id) },
						job,
						deps,
					),
				(seconds) => job.status?.(pauseMessage(seconds)),
				deps.wait,
			);
			job.done?.(`Saved: ${result.savedPath}`);
			saved.push({ clip, ...result });
			await hooks.saved?.(clip);
		} catch (error) {
			refused ||= error instanceof RateLimitError;
			job.fail?.(`Failed: ${error.message}`);
			failed.push({ clip, message: error.message });
		}
		hooks.settled?.(clip, index);
	}
	return { total: clips.length, saved, failed };
}

export { safeFolder, safeName };
