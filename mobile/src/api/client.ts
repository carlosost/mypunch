/**
 * mypunch API client — the ONLY file that talks to the backend over HTTP.
 * (Same idea as the backend's Gateway pattern: components never call fetch()
 * themselves; they call these functions. If the API changes, we fix one file.)
 *
 * Base URL is the LAN address of the Docker host running the api service
 * (port from .env API_PORT). Your phone and your computer must be on the same
 * Wi-Fi network. "localhost" would NOT work here — on the phone, localhost
 * means the phone itself, not your computer.
 */
export const API_BASE_URL = "http://192.168.68.57:8000"; // ← set to your machine's LAN IP

/**
 * TypeScript mirror of the backend's VideoOut schema (backend/src/schemas/
 * video.py). If the backend adds a field, add it here too — this is the
 * frontend's copy of the API contract.
 */
export interface VideoOut {
  id: string;
  title: string;
  status: "pending" | "transcoding" | "ready" | "failed";
  duration_seconds: number | null;
  playback_url: string | null;
  created_at: string;
}

/**
 * The backend returns either a RELATIVE url ("/v1/hls/...") when it streams
 * the video itself, or an ABSOLUTE url ("https://...") when a future S3/CDN
 * serves it directly (ADR-006). Relative ones need the base URL prepended.
 */
export function resolvePlaybackUrl(video: VideoOut): string | null {
  if (!video.playback_url) return null;
  return video.playback_url.startsWith("http")
    ? video.playback_url
    : `${API_BASE_URL}${video.playback_url}`;
}

/** GET /v1/videos — the library list. */
export async function listVideos(): Promise<VideoOut[]> {
  // fetch() is the built-in HTTP client; await pauses until the response
  // arrives without freezing the UI (JavaScript is single-threaded but async).
  const res = await fetch(`${API_BASE_URL}/v1/videos`);
  if (!res.ok) throw new Error(`listVideos failed: ${res.status}`);
  return res.json(); // parse the JSON body
}

/** POST /v1/videos/{id}/history — save "watched up to second N". */
export async function recordHistory(videoId: string, positionSeconds: number): Promise<void> {
  await fetch(`${API_BASE_URL}/v1/videos/${videoId}/history`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ position_seconds: positionSeconds }),
  }).catch(() => undefined); // history is best-effort; never break playback over it
}
