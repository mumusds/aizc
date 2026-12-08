"""What typed text is (docs/31 §3 and §4; decisions D06, D13): sensitive content and the label kept in its place,
whether live search may send the text, and the mode Enter will use. Rules only: no model is asked.

These are validation/reference_v2.py's rules. The web app's command-core holds them too
(frontend/packages/command-core/src/detect.ts), and contracts/vectors/secret_detect.json and mode_detect.json check
both. Where Python and JavaScript would read a pattern differently, both spell it out the same way:
- space is the one set app.commands.SPACE, in patterns, in trimming and in splitting lines;
- letters match in either case for ASCII only, and an IP address's digits are ASCII;
- a word's edge is an ASCII one (the reference's \b is Unicode, which also lets a key glued to Chinese text, as in
  我的密钥是sk-…, go unseen, and which each runtime reads with its own Unicode version);
- lengths count characters (code points);
- a link's host is read by hand, as urlsplit reads it, and kept in the label only as a plain ASCII host name.
Nothing here depends on a runtime's Unicode data. Beyond the reference, for the label's hard rule (docs/32 §4.4: no
sensitive part in it): a value found sensitive is taken out wherever else it appears too, and a host is left out when
it holds one. A private-key block in a long text still counts (docs/32 §4.3), with no label. A run of space is crossed
once by every pattern, so a long paste is looked at in linear time.
"""

import json
import re
from pathlib import Path
from typing import Literal, TypedDict

from app.commands import SPACE, parse_command, registry

Strength = Literal["strong", "weak"]


class Secret(TypedDict):
    short: bool  # short enough to be looked at (secret_short_max_lines, secret_short_max_chars)
    kinds: list[str]  # what was found, in the order found
    strength: Strength | None
    label: str  # the text with every sensitive part taken out: kept in clear, searchable
    fallback_kind: str | None  # what to call it when the label is empty


class Mode(TypedDict):
    mode: str
    command: str | None
    prompt_encrypt: bool  # a weak signal under "only prompt": the bar asks whether to encrypt


# contracts/enums.json's limits: app/contracts/enums.json is a link to the contract file, as the command registry is.
LIMITS: dict[str, int] = json.loads((Path(__file__).with_name("contracts") / "enums.json").read_text("utf-8"))["limits"]


_S = f"[{SPACE}]"  # one space character
_NS = f"[^{SPACE}]"  # one character that is not space
# A mark and the space around it, written so that a long run of space is crossed once: "space, an optional mark,
# space" would try every split of the run when what follows fails (quadratic in the run).
_MARK = f"{_S}*(?:([:：=]){_S}*)?"
_SET = f"{_S}*[:：=]{_S}*"  # a mark that must be there
_B, _E = r"(?<![A-Za-z0-9_])", r"(?![A-Za-z0-9_])"  # word edges (ASCII)
_ASCII = r"[!-~]+"


def _ci(*words: str) -> str:
    """Words in either case of ASCII letters only. A case-insensitive flag would also let U+017F (long s) be s and
    U+212A (Kelvin sign) be k, in Python alone U+0131 (dotless i) be i, and let [!-~] take those letters."""
    spelled = (
        "".join(f"[{c.lower()}{c.upper()}]" if c.isascii() and c.isalpha() else re.escape(c) for c in w) for w in words
    )
    return f"(?:{'|'.join(spelled)})"


# The Chinese keywords, by what they name: one file that command-core reads too.
_WORDS: dict[str, list[str]] = json.loads(Path(__file__).with_name("detect_words.json").read_text("utf-8"))


def _zh(*roles: str) -> str:
    return "|".join(re.escape(word) for role in roles for word in _WORDS[role])


_API_KEY = f"{_ci('api')}[_-]?{_ci('key')}"
_KEY_NAME = (
    f"(?:{_API_KEY}|{_ci('access')}[_-]?{_ci('key')}|{_ci('secret')}[_-]?{_ci('key')}|{_ci('token')}|{_zh('key')})"
)
_DIGIT = "[0-9]"  # an IP address's digits are ASCII (Python's \d would take any script's digits)
_OCTET = f"(?:25[0-5]|2[0-4]{_DIGIT}|1?{_DIGIT}?{_DIGIT})"

URL_RE = re.compile(f"https?://[^{SPACE}<>\"']+")
GIT_SCP_RE = re.compile(
    rf"{_B}git@([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?=$|[{SPACE},，;；])"
)
TRAILING_PUNCT = "。，；、,;)）】》>"
_IP_RE = re.compile(rf"(?<![0-9.])(?:{_OCTET}\.){{3}}{_OCTET}(?::{_DIGIT}{{1,5}})?(?![0-9.])")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
_PEM_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)")
_CONN_RE = re.compile(rf"{_B}[a-zA-Z][a-zA-Z0-9+.\-]*://([^{SPACE}/:@]+):([^{SPACE}/@]+)@[^{SPACE}/]+{_NS}*")
_KEY_RES = [
    re.compile(rf"{_B}sk-[A-Za-z0-9_\-]{{16,}}"),
    re.compile(rf"{_B}gh[pousr]_[A-Za-z0-9]{{20,}}"),
    re.compile(rf"{_B}github_pat_[A-Za-z0-9_]{{20,}}"),
    re.compile(rf"{_B}AKIA[0-9A-Z]{{16}}{_E}"),
    re.compile(rf"{_B}xox[baprs]-[A-Za-z0-9\-]{{10,}}"),
    re.compile(rf"{_KEY_NAME}{_SET}([!-~]{{8,}})"),
]
_PW_KW = rf"(?:{_zh('password')}|{_B}{_ci('password', 'passwd', 'pwd', 'pass')}{_E})"
_ADMIN_NAMES = ("root", "admin", "administrator", "sa", "ubuntu", "postgres", "mysql")  # the usual admin user names
_KNOWN_USERS = rf"{_B}{_ci(*_ADMIN_NAMES)}{_E}"
# A user name: after a strong keyword it may follow directly; "user" and "login" are common words, so they need a mark.
_USERNAME_RE = re.compile(
    rf"(?:(?:{_zh('username')}|{_B}{_ci('username')}{_E}){_MARK}"
    rf"|(?:{_zh('username_marked')}|{_B}{_ci('user', 'login')}{_E}){_SET})({_ASCII})"
)
_CREDENTIAL_RE = re.compile(rf"{_PW_KW}{_MARK}({_ASCII})")
_NEXT_TOKEN_RE = re.compile(rf"{_S}+({_ASCII})")
_KNOWN_USER_TOKEN_RE = re.compile(rf"{_KNOWN_USERS}{_S}+({_ASCII})")
_KNOWN_USER_RE = re.compile(_KNOWN_USERS)
_FALLBACK_ORDER = ["private_key", "api_key", "connection", "credential", "ip", "email"]
LABEL_MAX_CHARS = 200  # OpenAPI VaultItemWrite.label's maxLength, in characters
_LABEL_NOISE = re.compile(
    rf"(?:{_zh('password', 'username')}|{_B}{_ci('password', 'passwd', 'pwd', 'pass', 'username')}{_E}){_S}*[:：=]?"
)
_SPACES_RE = re.compile(f"{_S}+")
_LABEL_EDGES = " ,，;；:：-—|/"
# Where lines break: Python's str.splitlines, written out (\r\n, then each single breaker).
_LINE_BREAK = re.compile("\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
_STRONG = {"api_key", "private_key", "connection", "credential"}
_PRE_TRIGGER = re.compile(
    rf"{_B}"  # the edge the credential rules use: （password: is as near a password as password:
    rf"(?:{_ci(*_ADMIN_NAMES, 'password', 'passwd', 'pwd', 'pass', 'secret')}|{_KEY_NAME})"
    rf"(?![A-Za-z0-9_]){_MARK}[!-~]"
    rf"|(?:{_zh('username', 'password', 'key')}){_MARK}[!-~]"
)
# A key field begun, as the key rule reads one: a key's name with no edge on its left (service_token=) and a mark.
# Looked for in links too, where the key rule finds keys (?service_token=…).
_KEY_FIELD = re.compile(rf"{_KEY_NAME}{_SET}[!-~]")
_MARKS = ".,;:!?)]}>'\"*_~`。，；：\uff01\uff1f、）】》」』"  # marks that may follow a link in text or markup
_KEY_NAMED = re.compile(rf"{_KEY_NAME}$")  # a field's name that ends in a key's name, as the key rule reads one
_QUESTION = ("?", "\uff1f")  # ? and the full-width question mark
_HOST_NAME = re.compile("[A-Za-z0-9.-]+")
_WORD_CHARACTERS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"
)  # as _B and _E read them
VALUE_MIN = 4  # a value shorter than this is not looked for elsewhere: it would take parts of ordinary words


def _addresses(found: str) -> tuple[str, str]:
    """An IP address as found (with its port, if any) and without its port: a host name may hold either."""
    return found, found.partition(":")[0]


def trim(text: str) -> str:
    return text.strip(SPACE)


def lines(text: str) -> list[str]:
    """The lines that hold something other than space."""
    return [line for line in _LINE_BREAK.split(text) if trim(line)]


def _host_info(url: str) -> str:
    """What follows `//` up to the path, query or fragment, after its last `@`."""
    return re.split("[/?#]", url.split("://", 1)[-1], maxsplit=1)[0].rpartition("@")[2]


def host_of(url: str) -> str:
    """A link's host as urllib's urlsplit(url).hostname reads it, written out so command-core reads it alike (a
    browser's URL would turn a host into punycode, and urlsplit refuses some links): after `//` and before the path,
    query or fragment; after the last `@`; inside brackets after the first `[`, or else before the first `:`; ASCII
    letters lower-cased (urlsplit lower-cases every letter, by the runtime's Unicode), but not a zone after `%`."""
    info = _host_info(url)
    _, bracket, inside = info.partition("[")
    host = inside.partition("]")[0] if bracket else info.partition(":")[0]
    name, percent, zone = host.partition("%")
    return _ascii_lower(name) + percent + zone


def _ascii_lower(text: str) -> str:
    return "".join(c.lower() if "A" <= c <= "Z" else c for c in text)


def _query_keys(url: str) -> list[str]:
    """Every key field's value in a link's query (after ? and before #, fields split at &), however short: values to
    take out of the label (?token=xy&api_key=…). Whether the text is sensitive is the key rule's alone."""
    query = url.partition("#")[0].partition("?")[2]
    fields = (field.partition("=") for field in query.split("&"))
    found = [value for name, mark, value in fields if mark and value and _KEY_NAMED.search(name)]
    # Each value as it stands, and cut before each mark a sentence or markup may put after a link (?token=Demo1234).,
    # **[link](…?token=Demo1234)**): which marks belong to the value cannot be told, so every cut counts.
    return [cut for value in found for cut in (value, *(value[:i] for i, c in enumerate(value) if i and c in _MARKS))]


def _label_host(url: str, values: set[str]) -> str:
    """The host a link leaves in the label: a plain ASCII host name, not an IP address, holding no value found
    sensitive; anything else (brackets, other characters, an address inside the name) leaves nothing."""
    host = host_of(url)
    if "[" in _host_info(url) or not _HOST_NAME.fullmatch(host) or _IP_RE.fullmatch(host):
        return ""
    return "" if any(_occurrences(host, _ascii_lower(value)) for value in values) else host


def _occurrences(text: str, value: str) -> list[tuple[int, int]]:
    """Where a value appears in the text. One shorter than VALUE_MIN (a connection string's short password) counts
    only standing as a word of its own (ASCII edges), so that it does not take letters out of every other word."""
    found: list[tuple[int, int]] = []
    whole = len(value) < VALUE_MIN
    at = text.find(value)
    while at >= 0:
        end = at + len(value)
        if not whole or (not _word_character(text, at - 1) and not _word_character(text, end)):
            found.append((at, end))
        at = text.find(value, at + 1)
    return found


def _word_character(text: str, at: int) -> bool:
    return 0 <= at < len(text) and text[at] in _WORD_CHARACTERS


def _blanked(text: str, spans: list[tuple[int, int]]) -> str:
    """The text with every span written over by space, made in one pass (a copy per span would be quadratic in the
    number of private-key blocks)."""
    pieces: list[str] = []
    at = 0
    for start, end in sorted(spans):
        start = max(start, at)
        if end > start:
            pieces += [text[at:start], " " * (end - start)]
            at = end
    pieces.append(text[at:])
    return "".join(pieces)


def _password_like(token: str) -> bool:
    """Likely a password: printable ASCII, six or more, of two kinds of character at least, or digits only."""
    if len(token) < 6 or not re.fullmatch(_ASCII, token):
        return False
    kinds = sum(bool(re.search(p, token)) for p in ("[A-Za-z]", "[0-9]", "[^A-Za-z0-9]"))
    return kinds >= 2 or bool(re.fullmatch("[0-9]+", token))


def names_a_key(name: str) -> bool:
    """Whether a field's name is a key's, as the key rule reads one (api_key, access_token, token, 密钥, ...)."""
    return _KEY_NAMED.search(name) is not None


def detect_secret(text: str) -> Secret:
    """Whether the text holds something sensitive, how strongly, of which kinds, and the label made from the rest."""
    spans: list[tuple[int, int]] = []
    kinds: list[str] = []
    values: set[str] = set()  # what each rule found sensitive in itself (a password, a key, an address)

    def hit(kind: str, start: int, end: int, *found: str) -> None:
        spans.append((start, end))
        values.update(value for value in found if len(value) >= VALUE_MIN)
        if kind not in kinds:
            kinds.append(kind)

    for found in _PEM_RE.finditer(text):
        hit("private_key", *found.span())
    residual = _PEM_RE.sub(" ", text)
    short = (
        len(lines(residual)) <= LIMITS["secret_short_max_lines"]
        and len(trim(residual)) <= LIMITS["secret_short_max_chars"]
    )
    if not short:
        if spans:  # a private-key block counts in a long text too (docs/32 §4.3); the rest is not looked at: no label
            return {"short": False, "kinds": kinds, "strength": "strong", "label": "", "fallback_kind": "private_key"}
        return {"short": False, "kinds": [], "strength": None, "label": "", "fallback_kind": None}

    outside = work = _blanked(text, spans)  # the private keys blanked whole; their lines are no values
    for found in _CONN_RE.finditer(work):
        hit("connection", *found.span(), *found.group(0, 1))  # the string and its user
        values.add(found.group(2))  # and its password, however short
    connections = list(spans)
    work = _blanked(work, spans)
    # Links, as typed (a key inside one does not cut it short), except those that are connection strings: their host
    # goes to the label, then they are taken out of the text, so a path's user or login is no keyword.
    urls = [
        (m.start(), m.end(), m.group().rstrip(TRAILING_PUNCT))
        for m in URL_RE.finditer(outside)
        if not any(start <= m.start() < end for start, end in connections)  # a link inside one stays a link
    ]
    for pattern in _KEY_RES:
        keys = list(pattern.finditer(work))
        for found in keys:
            hit("api_key", *found.span(), found.group(found.lastindex or 0))
        work = _blanked(work, [found.span() for found in keys])  # what one pattern found, the next does not see

    for start, end, url in urls:
        # The link as typed and without its trailing marks: they may belong to a value (token=(v1)) or close what holds
        # the link ([link](…?token=…)).
        values.update(_query_keys(outside[start:end]), _query_keys(url))
        for found in _IP_RE.finditer(work[start:end]):
            hit("ip", start + found.start(), start + found.end(), *_addresses(found.group()))
    work = _blanked(work, [(start, end) for start, end, _url in urls])

    for found in _CREDENTIAL_RE.finditer(work):
        token = found.group(2)
        if (found.group(1) and len(token) >= 4) or _password_like(token):
            hit("credential", *found.span(), token)
    usernames = list(_USERNAME_RE.finditer(work))
    for found in usernames:
        after = _NEXT_TOKEN_RE.match(work, found.end())
        if after and _password_like(after.group(1)):
            hit("credential", found.start(), after.end(), after.group(1))  # the name: below
    for found in _KNOWN_USER_TOKEN_RE.finditer(work):
        if _password_like(found.group(1)):
            hit("credential", *found.span(), found.group(1))
    if urls and usernames:
        for found in usernames:
            hit("credential", *found.span())  # the name: below
    if "credential" in kinds:
        # A credential found: user-name keywords with their names, and the usual admin names, are sensitive too.
        spans.extend(found.span() for found in usernames)
        values.update(n for f in usernames if len(n := f.group(f.lastindex or 0)) >= VALUE_MIN)
        for found in _KNOWN_USER_RE.finditer(work):
            hit("credential", *found.span(), found.group())
    work = _blanked(work, spans)

    for found in _IP_RE.finditer(work):
        hit("ip", *found.span(), *_addresses(found.group()))
    for found in _EMAIL_RE.finditer(work):
        if GIT_SCP_RE.match(work, found.start()):
            continue  # git@host:owner/repo is a repository's address, not an email (a whole one: git@host: is not)
        hit("email", *found.span(), found.group())

    strength: Strength | None = "strong" if _STRONG & set(kinds) else ("weak" if kinds else None)
    if strength is None:
        return {"short": True, "kinds": [], "strength": None, "label": "", "fallback_kind": None}

    # The label: sensitive parts blanked, each link replaced by its host, the rest kept. No sensitive part may stay
    # (docs/32 §4.4): a value found goes wherever else it appears (a password typed twice), and a host holding one is
    # left out. The values are what the rules captured, read from the text with the private keys blanked.
    for value in values:
        spans.extend(_occurrences(outside, value))
    base = _blanked(text, spans)
    pieces: list[str] = []
    at = 0
    for start, end, url in urls:
        pieces += [base[at:start], f" {_label_host(url, values)} "]
        at = end
    pieces.append(base[at:])
    label = _SPACES_RE.sub(" ", _LABEL_NOISE.sub(" ", "".join(pieces))).strip(_LABEL_EDGES)
    if len(label) > LABEL_MAX_CHARS:
        label = label[: LABEL_MAX_CHARS - 1] + "…"
    # Taking parts out, or cutting the label, may leave a short value standing as a word of its own (a password glued
    # to its user name, in readerxy; or cut off before the rest of a word): looked for again in the label returned.
    # Every value is looked for again in the label returned (the cut's … may complete one, abc + … = abc…): a short
    # one standing as a word, a longer one anywhere. Each pass takes a character out at least, so the label's length
    # bounds the passes (ha!ha! leaves ha! standing).
    while standing := [span for value in values for span in _occurrences(label, value)]:
        label = _SPACES_RE.sub(" ", _blanked(label, standing)).strip(_LABEL_EDGES)
    fallback = next(kind for kind in _FALLBACK_ORDER if kind in kinds)
    return {"short": True, "kinds": kinds, "strength": strength, "label": label, "fallback_kind": fallback}


def live_search_allowed(text: str, command: str | None = None) -> bool:
    """Live search sends the text to the server: not when it holds something sensitive, nor when a credential looks
    about to be typed, nor under /encrypt (D13)."""
    if command == "encrypt":
        return False
    if detect_secret(text)["strength"] is not None:
        return False
    return not _KEY_FIELD.search(text) and not _PRE_TRIGGER.search(URL_RE.sub(" ", text))


def has_link(text: str) -> bool:
    return bool(URL_RE.search(text) or GIT_SCP_RE.search(text))


def detect_mode(
    text: str, has_files: bool = False, auto_encrypt_weak: str = "encrypt", short_text_enter: str = "search"
) -> Mode:
    """The mode Enter will use (D06): a command decides; otherwise encrypt, save, ask, save, and search (or memo,
    when the user set short_text_enter to memo), the first that applies."""
    parsed = parse_command(text)
    if parsed["command"]:
        command = next(c for c in registry()["commands"] if c["id"] == parsed["command"])
        return {"mode": command["mode"], "command": command["id"], "prompt_encrypt": False}
    secret = detect_secret(text)
    if secret["strength"] == "strong" or (secret["strength"] == "weak" and auto_encrypt_weak == "encrypt"):
        return {"mode": "secret", "command": None, "prompt_encrypt": False}
    prompt = secret["strength"] == "weak"
    stripped = trim(text)
    count = len(lines(stripped))
    if has_files or has_link(stripped):
        mode = "save"
    elif count <= 1 and stripped.endswith(_QUESTION):
        mode = "ask"
    elif count > 1 or len(stripped) > LIMITS["short_text_max_chars"]:
        mode = "save"
    else:
        mode = "memo" if short_text_enter == "memo" else "search"
    return {"mode": mode, "command": None, "prompt_encrypt": prompt}
