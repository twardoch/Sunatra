// this_file: chrome_extension/suno-tab.mjs
/**
 * Executed in the signed-in Suno tab with chrome.scripting.executeScript, so
 * every request uses the page's own session and first-party origin. Chrome
 * serializes only the function source, so it must stay self-contained.
 *
 * fetchLicense(clipId, deviceId) resolves one clip's fresh media URL and asks
 * Suno's player licensing endpoint for its content key and IV. The token that
 * signed the license comes back too: the key is wrapped under SHA-256 of it.
 *
 * Returned shape: { token, key, iv, glt, mediaUrl } or { error }. A 429 adds
 * { rate_limited, retry_after } so the caller can pause and ask again.
 * Never rejects: a rejected promise does not reach the caller.
 */

export async function fetchLicense(clipId, deviceId) {
	const signedOut =
		"No active Suno session was available. Reload your signed-in Suno Library and try again.";
	const changed = "Your Suno account changed during the download.";

	// Suno's auth server (a Clerk frontend API) mints a token for a session id.
	const AUTH_BASES = ["https://auth.suno.com", `${location.origin}/api/clerk`];
	const REFRESH_MARGIN_SECONDS = 60;

	function cookieValues(name) {
		return document.cookie
			.split(";")
			.map((part) => part.trim())
			.filter((part) => part.startsWith(`${name}=`))
			.map((part) => {
				const value = part.slice(name.length + 1);
				try {
					return decodeURIComponent(value);
				} catch {
					return value;
				}
			});
	}

	function claimsOf(token) {
		const parts = token.split(".");
		if (parts.length !== 3) return null;
		try {
			const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
			const padded = base64.padEnd(
				base64.length + ((4 - (base64.length % 4)) % 4),
				"=",
			);
			const bytes = Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
			return JSON.parse(new TextDecoder().decode(bytes));
		} catch {
			return null;
		}
	}

	// The page keeps its session JWT in the readable __session cookie. Take the
	// newest signed-in one; visitor tokens carry no user id.
	function signedInSession() {
		let best = null;
		for (const token of cookieValues("__session")) {
			const claims = claimsOf(token);
			if (!claims || claims["suno.com/claims/visitor"] === true) continue;
			if (typeof claims["suno.com/claims/user_id"] !== "string") continue;
			if (typeof claims.sid !== "string" || !claims.sid) continue;
			if (!best || (claims.exp ?? 0) > (best.claims.exp ?? 0))
				best = { token, claims };
		}
		return best;
	}

	async function mintToken(sessionId) {
		for (const base of AUTH_BASES) {
			try {
				const response = await fetch(
					`${base}/v1/client/sessions/${encodeURIComponent(sessionId)}/tokens`,
					{
						method: "POST",
						credentials: "include",
						headers: { "Content-Type": "application/x-www-form-urlencoded" },
						body: "",
					},
				);
				if (!response.ok) continue;
				const data = await response.json().catch(() => null);
				if (typeof data?.jwt === "string" && data.jwt) return data.jwt;
			} catch {
				// try the next auth address
			}
		}
		return null;
	}

	const rateLimited = (response) => ({
		error: "Suno rate-limited the download. Wait before trying again.",
		rate_limited: true,
		retry_after: Number(response.headers.get("retry-after")) || 0,
	});

	const headers = (token) => ({
		authorization: `Bearer ${token}`,
		"content-type": "application/json",
		"browser-token": JSON.stringify({
			token: btoa(JSON.stringify({ timestamp: Date.now() })),
		}),
		...(deviceId ? { "device-id": deviceId } : {}),
	});

	try {
		if (location.origin !== "https://suno.com") return { error: signedOut };
		const session = signedInSession();
		if (!session) return { error: signedOut };
		const owner = session.claims["suno.com/claims/user_id"];
		let token = session.token;
		if (
			(session.claims.exp ?? 0) - Date.now() / 1000 <
			REFRESH_MARGIN_SECONDS
		) {
			token = (await mintToken(session.claims.sid)) ?? token;
		}
		const stillSignedIn = () => {
			const claim = claimsOf(token);
			return claim?.["suno.com/claims/user_id"] === owner;
		};

		const request = (path, options = {}) =>
			fetch(`${location.origin}/a${path}`, {
				...options,
				headers: headers(token),
				cache: "no-store",
				credentials: "same-origin",
				redirect: "error",
				signal: AbortSignal.timeout(20_000),
			});

		const clipResponse = await request(
			`/api/clip/${encodeURIComponent(clipId)}`,
		);
		if (!stillSignedIn()) return { error: changed };
		if (clipResponse.status === 401 || clipResponse.status === 403)
			return { error: signedOut };
		if (clipResponse.status === 429) return rateLimited(clipResponse);
		if (!clipResponse.ok)
			return {
				error: `Suno could not describe the song (HTTP ${clipResponse.status}).`,
			};
		const clip = await clipResponse.json();
		if (clip?.user_id && clip.user_id !== owner)
			return { error: "This song belongs to another Suno account." };
		if (clip?.status && clip.status !== "complete")
			return { error: `The song is ${clip.status}, not complete.` };
		const mediaUrl =
			(clip?.media_urls ?? []).find(
				(media) => media?.delivery === "progressive" && media.url,
			)?.url ?? clip?.audio_url;
		if (
			typeof mediaUrl !== "string" ||
			!mediaUrl ||
			mediaUrl.includes("/api/forbidden")
		) {
			return {
				error: "Suno exposes no downloadable audio file for this song.",
			};
		}

		const licenseResponse = await request("/api/mango/rights", {
			method: "POST",
			body: JSON.stringify({
				content_params: { content_id: clipId, content_type: "clip" },
			}),
		});
		if (!stillSignedIn()) return { error: changed };
		if (licenseResponse.status === 401 || licenseResponse.status === 403)
			return { error: signedOut };
		if (licenseResponse.status === 429) return rateLimited(licenseResponse);
		if (!licenseResponse.ok)
			return {
				error: `Suno refused a license (HTTP ${licenseResponse.status}).`,
			};
		const license = await licenseResponse.json();
		if (!license?.key || !license?.iv)
			return { error: "The license response did not contain key/iv." };
		return {
			token,
			key: license.key,
			iv: license.iv,
			glt: license.glt,
			mediaUrl,
			...(typeof clip?.title === "string" ? { title: clip.title } : {}),
			...(typeof clip?.created_at === "string"
				? { created_at: clip.created_at }
				: {}),
		};
	} catch (error) {
		if (error?.name === "TimeoutError")
			return { error: "Suno did not answer in time." };
		return { error: String(error?.message ?? error) };
	}
}
