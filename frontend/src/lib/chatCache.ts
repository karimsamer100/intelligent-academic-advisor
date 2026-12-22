/**
 * In-memory cache of live chat replies (they carry `language` and `verdicts`,
 * which stored history turns do not), so a new chat keeps them when it moves
 * from "/" to "/c/:id".
 *
 * Every entry is tied to the account that created it and the whole cache is
 * cleared on sign-out or token expiry, so a second person using the same
 * browser tab never sees the first person's conversation.
 */
interface Entry<T> {
  owner: string;
  title: string;
  turns: T[];
}

const cache = new Map<string, Entry<unknown>>();

export function readChatCache<T>(owner: string | undefined, sessionId: string): { title: string; turns: T[] } | undefined {
  const entry = cache.get(sessionId);
  if (!entry || !owner || entry.owner !== owner) return undefined;
  return { title: entry.title, turns: entry.turns as T[] };
}

export function writeChatCache<T>(owner: string | undefined, sessionId: string, title: string, turns: T[]): void {
  if (!owner) return;
  cache.set(sessionId, { owner, title, turns });
}

export function dropChatCache(sessionId: string): void {
  cache.delete(sessionId);
}

export function clearChatCache(): void {
  cache.clear();
}
