const POST = /https?:\/\/(?:www\.|mobile\.)?(?:x|twitter)\.com\/([A-Za-z0-9_]{1,15})\/status\/(\d+)/gi;

export function parseLinks(text) {
  const posts = new Map();
  for (const [, user, id] of text.matchAll(POST)) {
    if (!posts.has(id)) posts.set(id, { id, url: `https://x.com/${user}/status/${id}` });
  }
  return [...posts.values()];
}
