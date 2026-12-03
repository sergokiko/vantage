/**
 * Which links the server fetches: one YouTube video (youtube.com/watch?v=…, youtu.be/…, /shorts/…,
 * /live/…, /embed/…). It refuses anything else, so the Fetch button waits for one of these.
 * The same rule as the server's `youtube_video_url`, which has the last word.
 */

const VIDEO_ID = /^[\w-]{11}$/;
const WATCH_HOSTS = new Set(['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com']);
const EMBED_HOSTS = new Set(['youtube-nocookie.com', 'www.youtube-nocookie.com']);
const ID_PATHS = new Set(['shorts', 'live', 'embed', 'v']);

/** The id of the YouTube video `link` points to, or null if it points to anything else. */
export function youtubeVideoId(link: string): string | null {
  let url: URL;
  try {
    url = new URL(link.trim());
  } catch {
    return null;
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
  if (url.username || url.password || !['', '80', '443'].includes(url.port)) return null;
  const host = url.hostname.replace(/\.$/, '');
  const [first, second, ...rest] = url.pathname.split('/').filter(Boolean);
  let id: string | null = null;
  if (host === 'youtu.be' && first && !second) id = first;
  else if (WATCH_HOSTS.has(host) && first === 'watch' && !second) id = url.searchParams.get('v');
  else if ((WATCH_HOSTS.has(host) || EMBED_HOSTS.has(host)) && first && ID_PATHS.has(first) && !rest.length)
    id = second ?? null;
  return id !== null && VIDEO_ID.test(id) ? id : null;
}
