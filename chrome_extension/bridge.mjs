// this_file: chrome_extension/bridge.mjs
/** Programmatic entry point used by `sunatra-cli download <song-ID>`. */

import { runBatch } from "./transfer.mjs";

const CLIP_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function normalizeClipId(value) {
	if (typeof value !== "string" || !CLIP_ID.test(value.trim()))
		throw new Error("Provide a Suno song ID (UUID).");
	return value.trim().toLowerCase();
}

/**
 * Resolve one clip's metadata and license in the signed-in Suno tab, then run
 * the same license -> fetch -> decrypt -> save pipeline as the side panel.
 */
export async function downloadClipById(id, options, deps) {
	const clipId = normalizeClipId(id);
	const format = options?.format ?? "original";
	if (format !== "original" && format !== "mp3")
		throw new Error("Choose original or mp3 format.");
	const licensed = await deps.license({ id: clipId });
	const clip = {
		id: clipId,
		...(licensed?.title ? { title: licensed.title } : {}),
		...(licensed?.created_at ? { created_at: licensed.created_at } : {}),
	};
	const outcome = await runBatch(
		[clip],
		{ format, folder: options?.folder ?? "Suno" },
		{ ...deps, license: async () => licensed },
	);
	if (outcome.failed.length) throw new Error(outcome.failed[0].message);
	const saved = outcome.saved[0];
	return {
		id: clipId,
		savedPath: saved.savedPath,
		format: saved.format,
		bytes: saved.bytes,
		...(clip.title ? { title: clip.title } : {}),
	};
}
