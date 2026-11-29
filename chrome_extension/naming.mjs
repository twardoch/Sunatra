// this_file: chrome_extension/naming.mjs
/** File and folder names Chrome's downloads API and Windows accept. */

const RESERVED_WINDOWS_NAME = /^(con|prn|aux|nul|com\d|lpt\d)$/i;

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
  if (chars.length > 120) clean = chars.slice(0, 120).join("").trim().replace(/[.\s]+$/g, "");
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

/**
 * A base file name per clip. Songs that share a title in one batch get a short
 * clip-id suffix appended so they cannot collide; unique titles stay clean.
 */
export function batchStems(clips) {
  const stems = new Map(clips.map((clip) => [clip.id, safeName(clip.title, clip.id)]));
  const counts = new Map();
  for (const stem of stems.values()) counts.set(stem, (counts.get(stem) ?? 0) + 1);
  for (const [id, stem] of stems) {
    if (counts.get(stem) > 1) stems.set(id, `${stem} [${id.slice(0, 8)}]`);
  }
  return stems;
}
