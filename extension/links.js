const POST = /https?:\/\/(?:www\.|mobile\.|m\.)?(?:x|twitter)\.com\/(i\/web|[A-Za-z0-9_]{1,15})\/status(?:es)?\/(\d+)/gi;

export function parseLinks(text) {
  const posts = new Map();
  for (const [, user, id] of text.matchAll(POST)) {
    if (!posts.has(id)) posts.set(id, { id, url: `https://x.com/${user.replace(/\/web$/i, '')}/status/${id}` });
  }
  return [...posts.values()];
}

export const otherLinks = (text) =>
  (text.match(/https?:\/\/\S+/gi) ?? []).filter((link) => !parseLinks(link).length).length;
