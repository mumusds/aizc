"""Old Word files and other OLE2 compound files made in a test, their bytes in plain sight (ADR-083 point 1: an upload
is an old Word file when it is a compound file whose directory holds a WordDocument stream)."""

import struct

# An old Word file, as an OLE2 compound file: its header, its FAT sectors (listed in the header, past 109 in DIFAT
# sectors), then its directory, a root entry and the entries given.
OLE2 = bytes.fromhex("d0cf11e0a1b11ae1")
FREE, END, FAT_SECTOR, DIFAT_SECTOR = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFC
STORAGE, STREAM, ROOT = 1, 2, 5


def entry(name: str, kind: int) -> bytes:
    named = (name + "\x00").encode("utf-16-le")
    links = struct.pack("<HBB3I", len(named), kind, 1, FREE, FREE, FREE)  # its length, type, colour, no siblings
    return named.ljust(64, b"\x00") + links + bytes(16 + 4 + 16) + struct.pack("<IQ", END, 0)  # an empty stream


def compound(entries: list[tuple[str, int]], shift: int = 9, unused: int = 0) -> bytes:
    """A compound file of 1 << shift byte sectors: FAT sectors, DIFAT sectors, `unused` sectors, the directory."""
    size = 1 << shift
    each = size // 4
    listed = b"".join(entry(name, kind) for name, kind in [("Root Entry", ROOT), *entries])
    directory = listed.ljust(-(-len(listed) // size) * size, b"\x00")
    held = len(directory) // size
    fats = difats = 0
    while True:  # each FAT sector maps `each` sectors, itself and the DIFAT sectors among them
        need = -(-(fats + difats + unused + held) // each)
        need_difats = -(-max(0, need - 109) // (each - 1))
        if (need, need_difats) == (fats, difats):
            break
        fats, difats = need, need_difats
    first = fats + difats + unused  # the directory's first sector
    chain = [*range(first + 1, first + held), END]
    fat = [FAT_SECTOR] * fats + [DIFAT_SECTOR] * difats + [FREE] * unused + chain
    fat += [FREE] * (fats * each - len(fat))
    ids = list(range(fats))
    difat = [*ids[:109], *[FREE] * (109 - min(fats, 109))]
    pages = []
    rest = ids[109:]
    for n in range(difats):
        page = rest[n * (each - 1) : (n + 1) * (each - 1)]
        page += [FREE] * (each - 1 - len(page))
        pages.append(struct.pack(f"<{each}I", *page, fats + n + 1 if n + 1 < difats else END))
    header = (
        OLE2
        + bytes(16)
        + struct.pack("<HHHHH", 0x3E, 3 if shift == 9 else 4, 0xFFFE, shift, 6)
        + bytes(6)
        + struct.pack("<9I", held if shift == 12 else 0, fats, first, 0, 4096, END, 0, fats if difats else END, difats)
        + struct.pack("<109I", *difat)
    )
    return b"".join(
        [header.ljust(size, b"\x00"), struct.pack(f"<{len(fat)}I", *fat), *pages, bytes(unused * size), directory]
    )


WORD_FILE = [("WordDocument", STREAM), ("1Table", STREAM), ("\x05SummaryInformation", STREAM)]


def doc() -> bytes:
    """An old Word file: its WordDocument, table and summary streams (empty)."""
    return compound(WORD_FILE)
