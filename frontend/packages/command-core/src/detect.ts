// What typed text is (docs/31 §3 and §4; decisions D06, D13): sensitive content and the label kept in its place,
// whether live search may send the text, and the mode Enter will use. Rules only: no model is asked.
//
// The API holds the same rules (backend/app/detect.py, from validation/reference_v2.py), and
// contracts/vectors/secret_detect.json and mode_detect.json check both. Where JavaScript and Python would read a
// pattern differently, both spell it out the same way:
// - space is the one set SPACE, in patterns, in trimming and in splitting lines;
// - letters match in either case for ASCII only, and an IP address's digits are ASCII;
// - a word's edge is an ASCII one (the reference's \b is Unicode, which also lets a key glued to Chinese text, as in
//   我的密钥是sk-…, go unseen, and which each runtime reads with its own Unicode version);
// - lengths count characters (code points), not UTF-16 units;
// - a link's host is read by hand, as Python's urlsplit reads it, and kept in the label only as a plain ASCII host name.
// Nothing here depends on a runtime's Unicode data. Beyond the reference, for the label's hard rule (docs/32 §4.4: no
// sensitive part in it): a value found sensitive is taken out wherever else it appears too, and a host is left out
// when it holds one. A private-key block in a long text still counts (docs/32 §4.3), with no label. A run of space is
// crossed once by every pattern, so a long paste is looked at in linear time.
import words from '../../../../backend/app/detect_words.json' with { type: 'json' };
import enums from '../../../../contracts/enums.json' with { type: 'json' };
import { COMMANDS, type CommandMode, type CommandId, parseCommand, SPACE, trim } from './commands.ts';

export const SECRET_KINDS = ['api_key', 'private_key', 'credential', 'connection', 'ip', 'email'] as const;
export type SecretKind = (typeof SECRET_KINDS)[number];
export type Strength = 'strong' | 'weak';
export const AUTO_MODES = ['save', 'search', 'ask', 'secret', 'memo'] as const;
export type AutoMode = (typeof AUTO_MODES)[number];

export interface Secret {
  short: boolean; // short enough to be looked at (secret_short_max_lines, secret_short_max_chars)
  kinds: SecretKind[]; // what was found, in the order found
  strength: Strength | null;
  label: string; // the text with every sensitive part taken out: kept in clear, searchable
  fallback_kind: SecretKind | null; // what to call it when the label is empty
}

export interface Mode {
  mode: AutoMode | CommandMode;
  command: CommandId | null;
  prompt_encrypt: boolean; // a weak signal under "only prompt": the bar asks whether to encrypt
}

export interface ModeOptions {
  hasFiles?: boolean;
  autoEncryptWeak?: 'encrypt' | 'prompt';
  shortTextEnter?: 'search' | 'memo';
}

const LIMITS = enums.limits;

const S = `[${SPACE}]`; // one space character
const NS = `[^${SPACE}]`; // one character that is not space
// A mark and the space around it, written so that a long run of space is crossed once: "space, an optional mark,
// space" would try every split of the run when what follows fails (quadratic in the run).
const MARK = `${S}*(?:([:：=])${S}*)?`;
const SET = `${S}*[:：=]${S}*`; // a mark that must be there
const B = '(?<![A-Za-z0-9_])';
const E = '(?![A-Za-z0-9_])'; // word edges (ASCII)
const ASCII = '[!-~]+';

/**
 * Words in either case of ASCII letters only. A case-insensitive flag would also let U+017F (long s) be s and
 * U+212A (Kelvin sign) be k, in Python alone U+0131 (dotless i) be i, and let [!-~] take those letters.
 */
function ci(...words: string[]): string {
  const spelled = words.map((word) =>
    Array.from(word, (c) => (/^[A-Za-z]$/.test(c) ? `[${c.toLowerCase()}${c.toUpperCase()}]` : c)).join(''),
  );
  return `(?:${spelled.join('|')})`;
}

// The Chinese keywords, by what they name: the API reads the same file (backend/app/detect_words.json).
type Role = 'password' | 'username' | 'username_marked' | 'key';
const zh = (...roles: Role[]): string => roles.flatMap((role) => words[role]).join('|');

const API_KEY = `${ci('api')}[_-]?${ci('key')}`;
const KEY_NAME = `(?:${API_KEY}|${ci('access')}[_-]?${ci('key')}|${ci('secret')}[_-]?${ci('key')}|${ci('token')}|${zh('key')})`;
const DIGIT = '[0-9]';
const OCTET = `(?:25[0-5]|2[0-4]${DIGIT}|1?${DIGIT}?${DIGIT})`;
const IP = `(?<![0-9.])(?:${OCTET}\\.){3}${OCTET}(?::${DIGIT}{1,5})?(?![0-9.])`;
const URL_SOURCE = `https?://[^${SPACE}<>"']+`;
const GIT_SCP_SOURCE = `${B}git@([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\\.git)?(?=$|[${SPACE},，;；])`;
const TRAILING_PUNCT = '。，；、,;)）】》>';
const ADMIN_NAMES = ['root', 'admin', 'administrator', 'sa', 'ubuntu', 'postgres', 'mysql']; // the usual admin user names
const KNOWN_USERS = `${B}${ci(...ADMIN_NAMES)}${E}`;
const PW_KW = `(?:${zh('password')}|${B}${ci('password', 'passwd', 'pwd', 'pass')}${E})`;

const all = (pattern: RegExp, text: string): RegExpExecArray[] => Array.from(text.matchAll(pattern));
const URL_RE = new RegExp(URL_SOURCE, 'gu');
const IP_RE = new RegExp(IP, 'gu');
const IP_WHOLE = new RegExp(`^(?:${IP})$`, 'u');
const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/gu;
const PEM_RE = /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)/gu;
const CONN_RE = new RegExp(
  `${B}[a-zA-Z][a-zA-Z0-9+.\\-]*://([^${SPACE}/:@]+):([^${SPACE}/@]+)@[^${SPACE}/]+${NS}*`,
  'gu',
);
const KEY_RES = [
  `${B}sk-[A-Za-z0-9_\\-]{16,}`,
  `${B}gh[pousr]_[A-Za-z0-9]{20,}`,
  `${B}github_pat_[A-Za-z0-9_]{20,}`,
  `${B}AKIA[0-9A-Z]{16}${E}`,
  `${B}xox[baprs]-[A-Za-z0-9\\-]{10,}`,
  `${KEY_NAME}${SET}([!-~]{8,})`,
].map((source) => new RegExp(source, 'gu'));
// A user name: after a strong keyword it may follow directly; "user" and "login" are common words, so they need a mark.
const USERNAME_RE = new RegExp(
  `(?:(?:${zh('username')}|${B}${ci('username')}${E})${MARK}` +
    `|(?:${zh('username_marked')}|${B}${ci('user', 'login')}${E})${SET})(${ASCII})`,
  'gu',
);
const CREDENTIAL_RE = new RegExp(`${PW_KW}${MARK}(${ASCII})`, 'gu');
const NEXT_TOKEN_RE = new RegExp(`${S}+(${ASCII})`, 'uy');
const KNOWN_USER_TOKEN_RE = new RegExp(`${KNOWN_USERS}${S}+(${ASCII})`, 'gu');
const KNOWN_USER_RE = new RegExp(KNOWN_USERS, 'gu');
const FALLBACK_ORDER: readonly SecretKind[] = ['private_key', 'api_key', 'connection', 'credential', 'ip', 'email'];
export const LABEL_MAX_CHARS = 200; // OpenAPI VaultItemWrite.label's maxLength, in characters
const LABEL_NOISE = new RegExp(
  `(?:${zh('password', 'username')}|${B}${ci('password', 'passwd', 'pwd', 'pass', 'username')}${E})${S}*[:：=]?`,
  'gu',
);
const SPACES_RE = new RegExp(`${S}+`, 'gu');
const LABEL_EDGES = new Set(' ,，;；:：-—|/');
// Where lines break: Python's str.splitlines, written out (\r\n, then each single breaker).
const LINE_BREAK = new RegExp(
  `\r\n|[${String.fromCodePoint(0x0a, 0x0d, 0x0b, 0x0c, 0x1c, 0x1d, 0x1e, 0x85, 0x2028, 0x2029)}]`,
  'u',
);
const STRONG: ReadonlySet<SecretKind> = new Set(['api_key', 'private_key', 'connection', 'credential']);
const PRE_TRIGGER = new RegExp(
  `${B}` + // the edge the credential rules use: （password: is as near a password as password:
    `(?:${ci(...ADMIN_NAMES, 'password', 'passwd', 'pwd', 'pass', 'secret')}|${KEY_NAME})` +
    `(?![A-Za-z0-9_])${MARK}[!-~]` +
    `|(?:${zh('username', 'password', 'key')})${MARK}[!-~]`,
  'u',
);
// A key field begun, as the key rule reads one: a key's name with no edge on its left (service_token=) and a mark.
// Looked for in links too, where the key rule finds keys (?service_token=…).
const KEY_FIELD = new RegExp(`${KEY_NAME}${SET}[!-~]`, 'u');
const MARKS = '.,;:!?)]}>\'"*_~`。，；：！？、）】》」』'; // marks that may follow a link in text or markup
const KEY_NAMED = new RegExp(`${KEY_NAME}$`, 'u'); // a field's name that ends in a key's name, as the key rule reads one
const HAS_URL = new RegExp(URL_SOURCE, 'u');
const HAS_GIT_SCP = new RegExp(GIT_SCP_SOURCE, 'u');
const GIT_SCP_AT = new RegExp(GIT_SCP_SOURCE, 'uy'); // a repository's address starting where lastIndex says
const HOST_NAME = /^[A-Za-z0-9.-]+$/u;
const VALUE_MIN = 4; // a value shorter than this is not looked for elsewhere: it would take parts of ordinary words
/** A match's last group (the value a rule captured), or the whole match when it has none. */
const last = (found: RegExpExecArray): string => (found.length > 1 ? found[found.length - 1] : found[0]) ?? '';
/** An IP address as found (with its port, if any) and without its port: a host name may hold either. */
const addresses = (found: string): string[] => [found, found.split(':', 1)[0] ?? ''];

/** The lines that hold something other than space. */
export function lines(text: string): string[] {
  return text.split(LINE_BREAK).filter((line) => trim(line) !== '');
}

/** Whether the text has more characters (code points, as Python counts) than the limit. */
function longerThan(text: string, limit: number): boolean {
  if (text.length <= limit) return false;
  if (text.length > 2 * limit) return true; // a character is one or two UTF-16 units
  return Array.from(text).length > limit;
}

function stripEdges(text: string): string {
  let start = 0;
  let end = text.length;
  while (start < end && LABEL_EDGES.has(text.charAt(start))) start += 1;
  while (end > start && LABEL_EDGES.has(text.charAt(end - 1))) end -= 1;
  return text.slice(start, end);
}

/** What follows `//` up to the path, query or fragment, after its last `@`. */
function hostInfo(url: string): string {
  const scheme = url.indexOf('://');
  const netloc = (scheme < 0 ? url : url.slice(scheme + 3)).split(/[/?#]/u, 1)[0] ?? '';
  return netloc.slice(netloc.lastIndexOf('@') + 1);
}

/**
 * A link's host as Python's urlsplit(url).hostname reads it, so the API reads it alike (a browser's URL would turn a
 * host into punycode, and refuse some links): after `//` and before the path, query or fragment; after the last `@`;
 * inside brackets after the first `[`, or else before the first `:`; ASCII letters lower-cased (urlsplit lower-cases
 * every letter, by the runtime's Unicode), but not a zone after `%`.
 */
export function hostOf(url: string): string {
  const info = hostInfo(url);
  const bracket = info.indexOf('[');
  let host: string;
  if (bracket >= 0) {
    const inside = info.slice(bracket + 1);
    const close = inside.indexOf(']');
    host = close < 0 ? inside : inside.slice(0, close);
  } else {
    const colon = info.indexOf(':');
    host = colon < 0 ? info : info.slice(0, colon);
  }
  const percent = host.indexOf('%');
  const name = percent < 0 ? host : host.slice(0, percent);
  return asciiLower(name) + host.slice(name.length);
}

/**
 * Every key field's value in a link's query (after ? and before #, fields split at &), however short: values to take
 * out of the label (?token=xy&api_key=…). Whether the text is sensitive is the key rule's alone.
 */
function queryKeys(url: string): string[] {
  const hash = url.indexOf('#');
  const before = hash < 0 ? url : url.slice(0, hash);
  const question = before.indexOf('?');
  if (question < 0) return [];
  return before
    .slice(question + 1)
    .split('&')
    .flatMap((field) => {
      const mark = field.indexOf('=');
      const value = mark < 0 ? '' : field.slice(mark + 1);
      if (mark < 0 || value === '' || !KEY_NAMED.test(field.slice(0, mark))) return [];
      // The value as it stands, and cut before each mark a sentence or markup may put after a link
      // (?token=Demo1234)., **[link](…?token=Demo1234)**): which marks belong to the value cannot be told, so every
      // cut counts.
      const cuts = [value];
      for (let i = 1; i < value.length; i += 1) if (MARKS.includes(value.charAt(i))) cuts.push(value.slice(0, i));
      return cuts; // the marks are single UTF-16 units, so a cut falls where Python's does
    });
}

/**
 * The host a link leaves in the label: a plain ASCII host name, not an IP address, holding no value found sensitive;
 * anything else (brackets, other characters, an address inside the name) leaves nothing.
 */
function labelHost(url: string, values: ReadonlySet<string>): string {
  const host = hostOf(url);
  if (hostInfo(url).includes('[') || !HOST_NAME.test(host) || IP_WHOLE.test(host)) return '';
  return [...values].some((value) => occurrences(host, asciiLower(value)).length > 0) ? '' : host;
}

const asciiLower = (text: string) => text.replace(/[A-Z]+/gu, (letters) => letters.toLowerCase());
const WORD_CHARACTER = /^[A-Za-z0-9_]$/u; // as B and E read them

/**
 * Where a value appears in the text. One shorter than VALUE_MIN (a connection string's short password) counts only
 * standing as a word of its own (ASCII edges), so that it does not take letters out of every other word.
 */
function occurrences(text: string, value: string): [number, number][] {
  const found: [number, number][] = [];
  const whole = Array.from(value).length < VALUE_MIN;
  for (let at = text.indexOf(value); at >= 0; at = text.indexOf(value, at + 1)) {
    const end = at + value.length;
    if (!whole || (!WORD_CHARACTER.test(text.charAt(at - 1)) && !WORD_CHARACTER.test(text.charAt(end)))) {
      found.push([at, end]);
    }
  }
  return found;
}

/**
 * The text with every span written over by space, made in one pass (a copy per span would be quadratic in the number
 * of private-key blocks).
 */
function blanked(text: string, spans: readonly [number, number][]): string {
  let out = '';
  let at = 0;
  for (const [start, end] of [...spans].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    const from = Math.max(start, at);
    if (end > from) {
      out += text.slice(at, from) + ' '.repeat(end - from);
      at = end;
    }
  }
  return out + text.slice(at);
}

/** Likely a password: printable ASCII, six or more, of two kinds of character at least, or digits only. */
function passwordLike(token: string): boolean {
  if (token.length < 6 || !/^[!-~]+$/u.test(token)) return false;
  const kinds = [/[A-Za-z]/u, /[0-9]/u, /[^A-Za-z0-9]/u].filter((pattern) => pattern.test(token)).length;
  return kinds >= 2 || /^[0-9]+$/u.test(token);
}

const span = (found: RegExpExecArray, offset = 0): [number, number] => [
  offset + found.index,
  offset + found.index + found[0].length,
];

/** Whether the text holds something sensitive, how strongly, of which kinds, and the label made from the rest. */
export function detectSecret(text: string): Secret {
  const none = (short: boolean): Secret => ({ short, kinds: [], strength: null, label: '', fallback_kind: null });
  const spans: [number, number][] = [];
  const kinds: SecretKind[] = [];
  const values = new Set<string>(); // what each rule found sensitive in itself (a password, a key, an address)
  const hit = (kind: SecretKind, start: number, end: number, ...found: string[]) => {
    spans.push([start, end]);
    for (const value of found) if (Array.from(value).length >= VALUE_MIN) values.add(value); // characters, as Python
    if (!kinds.includes(kind)) kinds.push(kind);
  };

  for (const found of all(PEM_RE, text)) hit('private_key', ...span(found));
  const residual = text.replace(PEM_RE, ' ');
  const short =
    lines(residual).length <= LIMITS.secret_short_max_lines &&
    !longerThan(trim(residual), LIMITS.secret_short_max_chars);
  if (!short) {
    // A private-key block counts in a long text too (docs/32 §4.3); the rest is not looked at: no label.
    if (spans.length) return { short: false, kinds, strength: 'strong', label: '', fallback_kind: 'private_key' };
    return none(false);
  }

  const outside = blanked(text, spans); // the private keys blanked whole; their lines are no values
  let work = outside;
  for (const found of all(CONN_RE, work)) {
    hit('connection', ...span(found), found[0], found[1] ?? ''); // the string and its user
    values.add(found[2] ?? ''); // and its password, however short
  }
  const connections = spans.slice();
  work = blanked(work, spans);
  // Links, as typed (a key inside one does not cut it short), except those that are connection strings: their host
  // goes to the label, then they are taken out of the text, so a path's user or login is no keyword.
  const urls = all(URL_RE, outside)
    .map((found) => {
      let url = found[0];
      while (url !== '' && TRAILING_PUNCT.includes(url.charAt(url.length - 1))) url = url.slice(0, -1);
      return { start: found.index, end: found.index + found[0].length, url };
    })
    .filter(({ start }) => !connections.some(([from, to]) => from <= start && start < to)); // one inside a link stays a link
  for (const pattern of KEY_RES) {
    const keys = all(pattern, work);
    for (const found of keys) hit('api_key', ...span(found), last(found));
    work = blanked(
      work,
      keys.map((found) => span(found)),
    ); // what one pattern found, the next does not see
  }
  for (const { start, end, url } of urls) {
    // The link as typed and without its trailing marks: they may belong to a value (token=(v1)) or close what holds
    // the link ([link](…?token=…)).
    for (const value of [...queryKeys(outside.slice(start, end)), ...queryKeys(url)]) values.add(value);
    for (const found of all(IP_RE, work.slice(start, end))) hit('ip', ...span(found, start), ...addresses(found[0]));
  }
  work = blanked(
    work,
    urls.map(({ start, end }) => [start, end]),
  );

  for (const found of all(CREDENTIAL_RE, work)) {
    const token = found[2] ?? '';
    if ((found[1] && token.length >= 4) || passwordLike(token)) hit('credential', ...span(found), token);
  }
  const usernames = all(USERNAME_RE, work);
  for (const found of usernames) {
    NEXT_TOKEN_RE.lastIndex = found.index + found[0].length;
    const after = NEXT_TOKEN_RE.exec(work);
    if (after && passwordLike(after[1] ?? '')) {
      hit('credential', found.index, NEXT_TOKEN_RE.lastIndex, after[1] ?? ''); // the name: below
    }
  }
  for (const found of all(KNOWN_USER_TOKEN_RE, work)) {
    if (passwordLike(found[1] ?? '')) hit('credential', ...span(found), found[1] ?? '');
  }
  if (urls.length && usernames.length) {
    for (const found of usernames) hit('credential', ...span(found)); // the name: below
  }
  if (kinds.includes('credential')) {
    // A credential found: user-name keywords with their names, and the usual admin names, are sensitive too.
    for (const found of usernames) {
      spans.push(span(found));
      if (Array.from(last(found)).length >= VALUE_MIN) values.add(last(found));
    }
    for (const found of all(KNOWN_USER_RE, work)) hit('credential', ...span(found), found[0]);
  }
  work = blanked(work, spans);

  for (const found of all(IP_RE, work)) hit('ip', ...span(found), ...addresses(found[0]));
  for (const found of all(EMAIL_RE, work)) {
    // git@host:owner/repo is a repository's address, not an email (a whole one: git@host: is not).
    GIT_SCP_AT.lastIndex = found.index;
    if (GIT_SCP_AT.test(work)) continue;
    hit('email', ...span(found), found[0]);
  }

  const strength: Strength | null = kinds.some((kind) => STRONG.has(kind)) ? 'strong' : kinds.length ? 'weak' : null;
  if (strength === null) return none(true);

  // The label: sensitive parts blanked, each link replaced by its host, the rest kept. No sensitive part may stay
  // (docs/32 §4.4): a value found goes wherever else it appears (a password typed twice), and a host holding one is
  // left out. The values are what the rules captured, read from the text with the private keys blanked.
  for (const value of values) spans.push(...occurrences(outside, value));
  const base = blanked(text, spans);
  let kept = '';
  let at = 0;
  for (const { start, end, url } of urls) {
    kept += `${base.slice(at, start)} ${labelHost(url, values)} `;
    at = end;
  }
  kept += base.slice(at);
  let label = stripEdges(kept.replace(LABEL_NOISE, ' ').replace(SPACES_RE, ' '));
  if (longerThan(label, LABEL_MAX_CHARS)) {
    const head = Array.from(label).slice(0, LABEL_MAX_CHARS - 1); // characters, as Python cuts
    label = `${head.join('')}…`;
  }
  // Taking parts out, or cutting the label, may leave a short value standing as a word of its own (a password glued
  // to its user name, in readerxy; or cut off before the rest of a word): looked for again in the label returned.
  // Every value is looked for again in the label returned (the cut's … may complete one, abc + … = abc…): a short one
  // standing as a word, a longer one anywhere. Each pass takes a character out at least, so the label's length bounds
  // the passes (ha!ha! leaves ha! standing).
  for (;;) {
    const standing = [...values].flatMap((value) => occurrences(label, value));
    if (standing.length === 0) break;
    label = stripEdges(blanked(label, standing).replace(SPACES_RE, ' '));
  }
  const fallback = FALLBACK_ORDER.find((kind) => kinds.includes(kind)) ?? null;
  return { short: true, kinds, strength, label, fallback_kind: fallback };
}

/**
 * Live search sends the text to the server: not when it holds something sensitive, nor when a credential looks about
 * to be typed, nor under /encrypt (D13).
 */
export function liveSearchAllowed(text: string, command: CommandId | null = null): boolean {
  if (command === 'encrypt') return false;
  if (detectSecret(text).strength !== null) return false;
  return !KEY_FIELD.test(text) && !PRE_TRIGGER.test(text.replace(URL_RE, ' '));
}

export function hasLink(text: string): boolean {
  return HAS_URL.test(text) || HAS_GIT_SCP.test(text);
}

/**
 * The mode Enter will use (D06): a command decides; otherwise encrypt, save, ask, save, and search (or memo, when the
 * user set short_text_enter to memo), the first that applies.
 */
export function detectMode(text: string, options: ModeOptions = {}): Mode {
  const { hasFiles = false, autoEncryptWeak = 'encrypt', shortTextEnter = 'search' } = options;
  const parsed = parseCommand(text);
  if (parsed.command) {
    const command = COMMANDS.find((c) => c.id === parsed.command);
    if (command) return { mode: command.mode, command: command.id, prompt_encrypt: false };
  }
  const secret = detectSecret(text);
  if (secret.strength === 'strong' || (secret.strength === 'weak' && autoEncryptWeak === 'encrypt')) {
    return { mode: 'secret', command: null, prompt_encrypt: false };
  }
  const prompt = secret.strength === 'weak';
  const stripped = trim(text);
  const count = lines(stripped).length;
  let mode: AutoMode;
  if (hasFiles || hasLink(stripped)) mode = 'save';
  else if (count <= 1 && (stripped.endsWith('?') || stripped.endsWith('？'))) mode = 'ask';
  else if (count > 1 || longerThan(stripped, LIMITS.short_text_max_chars)) mode = 'save';
  else mode = shortTextEnter === 'memo' ? 'memo' : 'search';
  return { mode, command: null, prompt_encrypt: prompt };
}
