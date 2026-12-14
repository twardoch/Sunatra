// this_file: chrome_extension/naming.mjs
/** File and folder names Chrome's downloads API and Windows accept. */

const RESERVED_WINDOWS_NAME = /^(con|prn|aux|nul|com\d|lpt\d)$/i;
const ISO_CREATION_TIME =
	/^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?$/;
const TITLE_BYTE_LIMIT = 180;
const UTF8 = new TextEncoder();

/**
 * Turn a title into a file name Chrome will accept: Windows-reserved
 * characters removed and, because Chrome's downloads API rejects them too,
 * "~" and invisible format characters (a Persian zero-width non-joiner becomes
 * a space). Falls back to the clip id when nothing is left.
 */
export function safeName(name, fallback) {
	let clean = (name ?? "")
		.replace(/\u200c/g, " ")
		.replace(/[<>:"/\\|?*~]|\p{Cc}|\p{Cf}/gu, "")
		.replace(/\s+/g, " ")
		.trim()
		.replace(/^[.\s]+|[.\s]+$/g, "");
	const chars = Array.from(clean);
	if (chars.length > 120)
		clean = chars
			.slice(0, 120)
			.join("")
			.trim()
			.replace(/[.\s]+$/g, "");
	if (RESERVED_WINDOWS_NAME.test(clean)) clean = `${clean}_`;
	return clean || fallback;
}

/** A folder inside Downloads; each part cleaned like a name, `.`/`..` dropped. */
export function safeFolder(raw) {
	return raw
		.split(/[\\/]+/)
		.map((part) => safeName(part, ""))
		.filter((part) => part && part !== "." && part !== "..")
		.join("/");
}

function creationStamp(value) {
	const match = typeof value === "string" && ISO_CREATION_TIME.exec(value);
	if (!match || new Date(match[1]).getUTCDate() !== Number(match[1].slice(-2)))
		return "000000000000";
	const date = new Date(match[2] ? value : `${value}Z`);
	if (
		!Number.isFinite(date.getTime()) ||
		date.getUTCFullYear() < 1 ||
		date.getUTCFullYear() > 9999
	) {
		return "000000000000";
	}
	return date.toISOString().slice(2, 19).replace(/\D/g, "");
}

function filenameTitle(value) {
	let title = "";
	let bytes = 0;
	// Leave room for the timestamp, UUID, extension and Chrome's copy suffix on decomposing filesystems.
	for (const char of safeName(value, "")) {
		bytes += UTF8.encode(char.normalize("NFD")).length;
		if (bytes > TITLE_BYTE_LIMIT) break;
		title += char;
	}
	return title.replace(/[.\s]+$/g, "");
}

/** The same clip has the same stem whether saved alone or in a batch. */
export function batchStems(clips) {
	return new Map(
		clips.map(({ id, title, created_at }) => {
			const clean = filenameTitle(title);
			return [
				id,
				`${creationStamp(created_at)}${clean ? ` - ${clean}` : ""} [${id.toLowerCase()}]`,
			];
		}),
	);
}
