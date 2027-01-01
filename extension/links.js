// One entry per kind of link: what it looks like, and the id and tidy link we use for it.
// An id also ends where the next link starts, as links are often pasted with nothing between them.
// The helper checks the tidy links again (SITES in helper/tapedeck.py).
const KINDS = [
  [/https?:\/\/(?:www\.|mobile\.|m\.)?(?:x|twitter)\.com\/(i\/web|[A-Za-z0-9_]{1,15})\/status(?:es)?\/(\d+)/gi,
    (user, id) => [id, `https://x.com/${user.replace(/\/web$/i, '')}/status/${id}`]],
  [/https?:\/\/(?:www\.|m\.)?tiktok\.com\/(@[\w.-]*)\/video\/(\d+)/gi,
    (user, id) => [`tiktok:${id}`, `https://www.tiktok.com/${user}/video/${id}`]],
  [/https?:\/\/(?:www\.|m\.)?tiktok\.com\/(?:v|embed(?:\/v\d)?)\/(\d+)/gi,
    (id) => [`tiktok:${id}`, `https://www.tiktok.com/@/video/${id}`]],
  [/https?:\/\/(vm|vt)\.tiktok\.com\/(\w+?)(?=https?:\/\/|\W|$)/gi,
    (host, code) => [`tiktok:${code}`, `https://${host.toLowerCase()}.tiktok.com/${code}`]],
  [/https?:\/\/(?:www\.|m\.)?tiktok\.com\/t\/(\w+?)(?=https?:\/\/|\W|$)/gi,
    (code) => [`tiktok:${code}`, `https://www.tiktok.com/t/${code}`]],
  [/https?:\/\/(?:www\.|m\.)?instagram\.com\/(?:(?!share\/)[\w.]+\/)?(p|tv|reel)s?\/(?!audio\/)([\w-]+?)(?=https?:\/\/|[^\w-]|$)/gi,
    (type, code) => [`instagram:${code}`, `https://www.instagram.com/${type.toLowerCase()}/${code}`]],
  [/https?:\/\/(?:(?:(?:www|m|music)\.)?youtube(?:-nocookie)?\.com\/(?:(?:watch\/?)?\?(?:[^\s#?]*?&(?:amp;)?)?v=|(?:shorts|live|embed|v|e|watch)\/)|youtu\.be\/(?:watch\?v=)?)(?!videoseries|live_stream)([\w-]{11})(?:(?![\w-])|(?=https?:\/\/))/gi,
    (id) => [`youtube:${id}`, `https://www.youtube.com/watch?v=${id}`]],
];

export function parseLinks(text) {
  const found = KINDS.flatMap(([pattern, tidy]) =>
    [...text.matchAll(pattern)].map((match) => ({ at: match.index, tidy: tidy(...match.slice(1)) })));
  const posts = new Map();
  for (const { tidy: [id, url] } of found.sort((a, b) => a.at - b.at)) {
    if (!posts.has(id)) posts.set(id, { id, url });
  }
  return [...posts.values()];
}

const skipped = (text) => (text.match(/https?:\/\/\S+/gi) ?? []).filter((link) => !parseLinks(link).length);

export const otherLinks = (text) => skipped(text).length;

// Whether a skipped link is from a site we support, such as a profile or a photo.
export const notAVideo = (text) =>
  skipped(text).some((link) => /^https?:\/\/(?:[\w-]+\.)*(?:(?:x|twitter|tiktok|instagram|youtube(?:-nocookie)?)\.com|youtu\.be)(?:[/?#]|$)/i.test(link));

// The best name for a tidy link before the site has told us who posted it.
export function whose(url) {
  const { host, pathname } = new URL(url);
  const [first] = pathname.slice(1).split('/');
  if (host === 'x.com') return first === 'i' ? 'X post' : `@${first}`;
  if (host.endsWith('tiktok.com')) return /^@./.test(first) ? first : 'TikTok video';
  if (host.endsWith('youtube.com')) return 'YouTube video';
  return first === 'reel' ? 'Instagram reel' : 'Instagram post';
}

// Not YouTube: it can ban an account that is used for this.
const LOGINS = { 'x.com': ['x.com', 'twitter.com'], 'tiktok.com': ['tiktok.com'], 'instagram.com': ['instagram.com'] };

// Which sites' cookies these links need when the login is on.
export const loginDomains = (items) =>
  [...new Set(items.flatMap(({ url }) => LOGINS[new URL(url).host.split('.').slice(-2).join('.')] ?? []))];
