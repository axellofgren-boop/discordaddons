// The friends file: fun facts about the people in your calls, so Bosse "knows" you.
// It lives only in the Codespace (git ignores it, so it never goes to GitHub).
// Bosse reads it each time he joins a call, so edits count from the next /join.
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const MAX_CHARS = 4000; // keeps each reply cheap on the free limits

export function friendsPath(file = process.env.FRIENDS_FILE?.trim() || 'friends.md') {
  return path.isAbsolute(file) ? file : path.join(root, file);
}

/** The file's text (comments and blank lines removed), or '' when there is none. */
export function loadFriends(file = friendsPath()) {
  if (!existsSync(file)) return '';
  const text = readFileSync(file, 'utf8')
    .replace(/<!--[\s\S]*?-->/g, '')
    .split('\n')
    .filter((line) => line.trim())
    .join('\n')
    .trim();
  return text.length > MAX_CHARS ? `${text.slice(0, MAX_CHARS)}\n(cut off: file too long)` : text;
}
