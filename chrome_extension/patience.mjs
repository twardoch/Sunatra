// this_file: chrome_extension/patience.mjs
/** Pause and retry when Suno asks for fewer requests. Shared by library scans and downloads. */

// Suno allows a few dozen quick requests, then asks callers to slow down.
const WAITS = [30, 60, 120];
const LONGEST_WAIT = 300;

const sleep = (seconds) =>
	new Promise((resolve) => setTimeout(resolve, seconds * 1000));

/** `retryAfter` is the server's Retry-After in seconds, or 0 when it gave none. */
export class RateLimitError extends Error {
	constructor(message, retryAfter = 0) {
		super(message);
		this.name = "RateLimitError";
		this.retryAfter = Number(retryAfter) || 0;
	}
}

export const pauseMessage = (seconds) =>
	`Suno asked for a pause. Continuing in ${seconds} seconds…`;

/** Run `attempt` again after each pause; the last RateLimitError reaches the caller. */
export async function patiently(attempt, onWait = () => {}, wait = sleep) {
	for (const seconds of WAITS) {
		try {
			return await attempt();
		} catch (error) {
			if (!(error instanceof RateLimitError)) throw error;
			const pause = Math.min(Math.max(error.retryAfter, seconds), LONGEST_WAIT);
			onWait(pause);
			await wait(pause);
		}
	}
	return attempt();
}
