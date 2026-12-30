// this_file: chrome_extension/library.mjs
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

export function parseIndex(data) {
	if (
		data?.schema !== "sunatra.local.v1" ||
		!Array.isArray(data.clip_ids) ||
		!data.clip_ids.every((id) => typeof id === "string" && uuid.test(id))
	) {
		throw new Error(
			"Choose a Sunatra local index JSON file exported by the desktop app.",
		);
	}
	return [...new Set(data.clip_ids.map((id) => id.toLowerCase()))];
}

const AUDIO = /\.(?:mp3|wav|wave|m4a|mp4|flac)$/i;
const DOWNLOAD_NAME =
	/^\d{12}(?: - .+)? \[([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\](?: \(\d+\))?$/i;
const ANY_ID =
	/(?<![0-9a-f])[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}(?![0-9a-f])/gi;

/** Clip IDs named by audio files, by the same filename rules as the desktop scanner. */
export function idsFromNames(names) {
	const ids = new Set();
	for (const name of names) {
		if (!AUDIO.test(name)) continue;
		const stem = name.replace(AUDIO, "");
		const found = new Set(
			(DOWNLOAD_NAME.exec(stem)?.slice(1) ?? stem.match(ANY_ID) ?? []).map(
				(id) => id.toLowerCase(),
			),
		);
		if (found.size === 1) ids.add([...found][0]);
	}
	return [...ids];
}

/** The title, or the first sung line for the many songs Suno leaves untitled. */
export function songName(clip) {
	const title = clip.title?.replace(/\s+/g, " ").trim();
	if (title) return title;
	const sung = clip.lyrics
		?.split("\n")
		.map((line) => line.trim())
		.find((line) => line && !/^[[(]/.test(line));
	return sung ? `“${Array.from(sung).slice(0, 60).join("")}”` : "Untitled";
}

// Suno allows a few dozen quick page reads, then asks callers to slow down.
const RATE_LIMIT_WAITS = [30, 60, 120];

const sleep = (seconds) =>
	new Promise((resolve) => setTimeout(resolve, seconds * 1000));

/** Read one page, waiting and resuming when Suno asks the scan to slow down. */
async function loadPatiently(loadPage, cursor, onWait, wait) {
	for (const seconds of RATE_LIMIT_WAITS) {
		const result = await loadPage(cursor);
		if (!result?.rate_limited) return result;
		const pause = Math.min(Math.max(result.retry_after || 0, seconds), 300);
		onWait(pause);
		await wait(pause);
	}
	return loadPage(cursor);
}

export async function scanLibrary(
	loadPage,
	onProgress,
	onWait = () => {},
	wait = sleep,
) {
	const clips = {};
	const seen = new Set();
	let account;
	let cursor = null;
	for (let page = 1; ; page += 1) {
		const result = await loadPatiently(loadPage, cursor, onWait, wait);
		if (result?.error) throw new Error(result.error);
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
			return {
				schema: "sunatra.library.v1",
				clips,
				exported_at: new Date().toISOString(),
			};
		}
		if (
			typeof result.next_cursor !== "string" ||
			!result.next_cursor ||
			seen.has(result.next_cursor)
		) {
			throw new Error("Suno returned a missing or repeated page cursor.");
		}
		cursor = result.next_cursor;
		seen.add(cursor);
	}
}

// Executed in the Suno tab. Chrome serializes this function without its module scope.
export async function readSunoPage(cursor, deviceId) {
	const changed = { error: "Your Suno account changed during the scan." };
	const signedOut = {
		error:
			"No active Suno session was available. Open your signed-in Suno Library in Chrome and reload it.",
	};

	const rateLimited = (response) => ({
		error: "Suno rate-limited the scan. Wait before trying again.",
		rate_limited: true,
		retry_after: Number(response.headers?.get("retry-after")) || 0,
	});

	// Suno's current web app uses a native session provider instead of window.Clerk.
	function activeSession() {
		let session = null;
		for (const entry of document.cookie.split(";")) {
			const cookie = entry.trim();
			if (!cookie.startsWith("__session=")) continue;
			try {
				const token = decodeURIComponent(cookie.slice("__session=".length));
				const parts = token.split(".");
				if (parts.length !== 3) continue;
				const claims = JSON.parse(
					atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")),
				);
				const owner = claims["suno.com/claims/user_id"];
				const id = claims.sid;
				if (
					claims["suno.com/claims/visitor"] === true ||
					typeof owner !== "string" ||
					typeof id !== "string" ||
					!owner ||
					!id ||
					!Number.isFinite(claims.exp) ||
					claims.exp <= Date.now() / 1000
				)
					continue;
				const issued = Number.isFinite(claims.iat) ? claims.iat : claims.exp;
				if (!session || issued > session.issued)
					session = { token, id, owner, issued };
			} catch {
				// A malformed cookie cannot authenticate a request.
			}
		}
		return session;
	}

	try {
		if (location.origin !== "https://suno.com") return signedOut;
		const session = activeSession();
		if (!session) return signedOut;
		const { token, id: sessionId, owner } = session;

		const sessionIsCurrent = () => {
			const active = activeSession();
			return active?.id === sessionId && active.owner === owner;
		};

		const request = (path, options) =>
			fetch(`https://suno.com/a${path}`, {
				...options,
				headers: {
					authorization: `Bearer ${token}`,
					"content-type": "application/json",
					"device-id": deviceId,
					"browser-token": JSON.stringify({
						token: btoa(JSON.stringify({ timestamp: Date.now() })),
					}),
				},
				cache: "no-store",
				signal: AbortSignal.timeout(20_000),
				redirect: "error",
			});

		// Suno confirms the owner before the session's claims can scope a library read.
		const identity = await request("/api/session/");
		if (!sessionIsCurrent()) return changed;
		if (!identity.ok) {
			if (identity.status === 401 || identity.status === 403) return signedOut;
			if (identity.status === 429)
				return rateLimited(identity);
			return {
				error: `Suno session request failed (HTTP ${identity.status}).`,
			};
		}
		const { user } = await identity.json();
		if (!sessionIsCurrent()) return changed;
		if (!user?.id) return signedOut;
		if (user.id !== owner) {
			return {
				error:
					"Suno's session does not match the active account. Reload your Suno Library and try again.",
			};
		}

		const response = await request("/api/feed/v3", {
			method: "POST",
			body: JSON.stringify({
				cursor,
				limit: 50,
				filters: {
					trashed: "False",
					user: { presence: "True", userId: owner },
				},
			}),
		});
		if (!sessionIsCurrent()) return changed;
		if (!response.ok) {
			if (response.status === 429)
				return rateLimited(response);
			return {
				error: `Suno library request failed (HTTP ${response.status}).`,
			};
		}

		const { clips: raw, has_more, next_cursor } = await response.json();
		if (!sessionIsCurrent()) return changed;
		if (!Array.isArray(raw))
			return { error: "Suno returned an unexpected library page." };
		const clips = [];
		for (const clip of raw) {
			if (clip?.user_id && clip.user_id !== owner) continue;
			if (
				typeof clip?.id !== "string" ||
				!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(clip.id)
			) {
				return { error: "Suno returned a song without a valid clip ID." };
			}
			const metadata = clip.metadata || {};
			const item = { id: clip.id.toLowerCase() };
			const cover =
				clip.image_large_url ||
				clip.image_url ||
				clip.cover_image_large_url ||
				clip.cover_image_url;
			for (const [key, value] of Object.entries({
				title: clip.title,
				artist: clip.display_name,
				lyrics: metadata.prompt ?? clip.lyrics,
				created_at: clip.created_at,
				tags: metadata.tags ?? clip.tags,
				cover_url:
					typeof cover === "string" &&
					/^https:\/\/cdn[0-9]*\.suno\.ai\/[a-z0-9_./%-]+\.(?:jpe?g|png|webp|avif)$/i.test(
						cover,
					)
						? cover
						: undefined,
				model: clip.model_name ?? clip.major_model_version ?? clip.model,
			})) {
				if (typeof value === "string" && value.trim()) item[key] = value;
			}
			const duration = metadata.duration ?? clip.duration;
			if (Number.isFinite(duration) && duration >= 0) item.duration = duration;
			const liked = clip.is_liked ?? clip.liked ?? clip.reaction?.is_liked;
			if (typeof liked === "boolean") item.liked = liked;
			if (clip.reaction?.reaction_type === "L" || clip.vote === "up")
				item.liked = true;
			clips.push(item);
		}
		const account = await crypto.subtle.digest(
			"SHA-256",
			new TextEncoder().encode(JSON.stringify([deviceId, sessionId, owner])),
		);
		if (!sessionIsCurrent()) return changed;
		return {
			clips,
			has_more,
			next_cursor,
			account: btoa(String.fromCharCode(...new Uint8Array(account))),
		};
	} catch {
		return {
			error:
				"Could not read the Suno library. Reload your signed-in Suno tab and try again.",
		};
	}
}
