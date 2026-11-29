// this_file: chrome_extension/library.mjs
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

export function parseIndex(data) {
  if (data?.schema !== "sunatra.local.v1" || !Array.isArray(data.clip_ids) ||
      !data.clip_ids.every(id => typeof id === "string" && uuid.test(id))) {
    throw new Error("Choose a Sunatra local index JSON file exported by the desktop app.");
  }
  return [...new Set(data.clip_ids.map(id => id.toLowerCase()))];
}

export async function scanLibrary(loadPage, onProgress) {
  const clips = {};
  const seen = new Set();
  let account;
  let cursor = null;
  for (let page = 1; ; page += 1) {
    const result = await loadPage(cursor);
    if (!Array.isArray(result?.clips) || typeof result.has_more !== "boolean") {
      throw new Error("Suno returned an unexpected library page.");
    }
    if (page > 1 && result.account !== account) {
      throw new Error("Your Suno account changed during the scan.");
    }
    account = result.account;
    for (const { id, ...fields } of result.clips) {
      clips[id] = { ...fields, ...clips[id] };
    }
    onProgress(page, Object.keys(clips).length);
    if (!result.has_more) {
      return { schema: "sunatra.library.v1", clips, exported_at: new Date().toISOString() };
    }
    if (typeof result.next_cursor !== "string" || !result.next_cursor || seen.has(result.next_cursor)) {
      throw new Error("Suno returned a missing or repeated page cursor.");
    }
    cursor = result.next_cursor;
    seen.add(cursor);
  }
}

// Executed in the Suno tab. Chrome serializes this function without its module scope.
export async function readSunoPage(cursor, deviceId) {
  try {
    const session = window.Clerk?.session;
    const owner = JSON.parse(window.localStorage.getItem("session"))?.identity?.id;
    const token = await session?.getToken();
    if (!owner || !token) return { error: "Sign in to Suno and reload the Library tab." };

    const response = await fetch("https://studio-api-prod.suno.com/api/feed/v3", {
      method: "POST",
      headers: {
        authorization: `Bearer ${token}`,
        "content-type": "application/json",
        "device-id": deviceId,
        "browser-token": JSON.stringify({ token: btoa(JSON.stringify({ timestamp: Date.now() })) }),
      },
      body: JSON.stringify({ cursor, limit: 50, filters: {
        trashed: "False", user: { presence: "True", userId: owner },
      } }),
      signal: AbortSignal.timeout(20_000),
      redirect: "error",
    });
    if (!response.ok) {
      if (response.status === 429) return { error: "Suno rate-limited the scan. Wait before trying again." };
      return { error: `Suno library request failed (HTTP ${response.status}).` };
    }

    const { clips: raw, has_more, next_cursor } = await response.json();
    if (!Array.isArray(raw)) return { error: "Suno returned an unexpected library page." };
    const clips = [];
    for (const clip of raw) {
      if (clip?.user_id && clip.user_id !== owner) continue;
      if (typeof clip?.id !== "string" || !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(clip.id)) {
        return { error: "Suno returned a song without a valid clip ID." };
      }
      const metadata = clip.metadata || {};
      const item = { id: clip.id.toLowerCase() };
      const cover = clip.image_large_url || clip.image_url || clip.cover_image_large_url || clip.cover_image_url;
      for (const [key, value] of Object.entries({
        title: clip.title,
        artist: clip.display_name,
        lyrics: metadata.prompt ?? clip.lyrics,
        created_at: clip.created_at,
        tags: metadata.tags ?? clip.tags,
        cover_url: typeof cover === "string"
          && /^https:\/\/cdn[0-9]*\.suno\.ai\/[a-z0-9_./%-]+\.(?:jpe?g|png|webp|avif)$/i.test(cover) ? cover : undefined,
        model: clip.model_name ?? clip.major_model_version ?? clip.model,
      })) {
        if (typeof value === "string" && value.trim()) item[key] = value;
      }
      const duration = metadata.duration ?? clip.duration;
      if (Number.isFinite(duration) && duration >= 0) item.duration = duration;
      const liked = clip.is_liked ?? clip.liked ?? clip.reaction?.is_liked;
      if (typeof liked === "boolean") item.liked = liked;
      if (clip.reaction?.reaction_type === "L" || clip.vote === "up") item.liked = true;
      clips.push(item);
    }
    const account = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(deviceId + owner));
    return { clips, has_more, next_cursor, account: btoa(String.fromCharCode(...new Uint8Array(account))) };
  } catch {
    return { error: "Could not read the Suno library. Reload your signed-in Suno tab and try again." };
  }
}
