"""Synthetic fixtures for the tests.

Everything here is made up: chunk payloads are filler bytes, song names are
random-looking four-letter ids, and the "game install" is a folder holding a
tiny startup.arc with a hand-written musicdb.xml plus a zero-filled stand-in
for gamemdx.dll that only carries the routing-table marker. No real game data
is used or needed.
"""
from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def load_tool():
    """Import dirty_patch_1.0.py (the dots in the name rule out a plain import)."""
    if "dirty_patch_tool" in sys.modules:
        return sys.modules["dirty_patch_tool"]
    spec = importlib.util.spec_from_file_location("dirty_patch_tool", REPO / "dirty_patch_1.0.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dirty_patch_tool"] = mod
    spec.loader.exec_module(mod)
    mod.load_dependencies()
    return mod


import arc_toolkit as at  # noqa: E402

SP = at.SP_CHART_TYPES
DP = at.DP_CHART_TYPES


def chunk(ctype: int, param: int, payload: bytes, count: int = 0) -> bytes:
    if len(payload) % 4:
        payload += b"\x00" * (4 - len(payload) % 4)
    return struct.pack("<IHHHH", 12 + len(payload), ctype, param, count, 0) + payload


def tempo_chunk(bpm: float = 150.0, stop_ms: int = 0) -> bytes:
    # two tempo points, one measure apart; stop_ms changes the timing bytes
    ticks = [0, 4096]
    ms = [0, int(round(4 * 60000 / bpm)) + stop_ms]
    return chunk(1, 0x0960, struct.pack("<2i2i", *ticks, *ms), count=2)


def event_chunk() -> bytes:
    return chunk(2, 0x0001, struct.pack("<2i", 0, 4096), count=2)


def step_chunk(chart_id: int, tag: int = 0) -> bytes:
    # filler "step data" whose bytes identify the chart (and an optional variant tag)
    body = struct.pack("<HH", chart_id, tag) + bytes([chart_id & 0xFF, tag & 0xFF]) * 6
    return chunk(3, chart_id, body, count=1)


def make_ssq(chart_ids, bpm: float = 150.0, stop_ms: int = 0, tag: int = 0) -> bytes:
    out = tempo_chunk(bpm, stop_ms) + event_chunk()
    for cid in chart_ids:
        out += step_chunk(cid, tag)
    return out + b"\x00\x00\x00\x00"


def music_block(bn: str, mcode: int, difflv, title: str = None) -> str:
    title = title or bn
    la = " ".join("0" if d else "-1" for d in difflv)
    return (f'<music><mcode __type="u32">{mcode}</mcode><basename>{bn}</basename>'
            f"<title>{title}</title><title_yomi>{title}</title_yomi><artist>x</artist>"
            f'<bpmmax __type="u16">150</bpmmax><series __type="u8">21</series>'
            f'<limited_ary __type="s32" __count="10">{la}</limited_ary>'
            f'<diffLv __type="u8" __count="10">{" ".join(map(str, difflv))}</diffLv></music>')


def musicdb(blocks) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?><mdb>\r\n' + "".join(blocks) + "</mdb>"


# a handful of filler entries so the target's tag vocabulary is >= 8 tags
FILLER = [music_block(f"zz{i:02d}", 100 + i, [1, 2, 3, 4, 0, 0, 2, 3, 4, 0]) for i in range(3)]


def add_song_buffer_code(dll: bytearray, size: int) -> None:
    """Give the stand-in DLL a PE header and the two instructions that size the
    game's song-list buffer, laid out the way the real DLL has them."""
    import struct
    pe = 0x80
    struct.pack_into("<I", dll, 0x3C, pe)
    dll[pe:pe + 4] = b"PE\0\0"
    struct.pack_into("<H", dll, pe + 6, 1)       # one section
    struct.pack_into("<H", dll, pe + 20, 0xF0)   # optional header size
    sec = pe + 24 + 0xF0
    dll[sec:sec + 8] = b".text\0\0\0"
    struct.pack_into("<IIII", dll, sec + 8, 0x3000, 0x1000, 0x3000, 0x400)
    code, text = 0x1000, 0x2000
    dll[text - 1:text + len(at.MUSICDB_PATH_STRING) + 1] = b"\0" + at.MUSICDB_PATH_STRING + b"\0"
    alloc = b"\x45\x33\xC0\xBA" + struct.pack("<I", size) + b"\xE8\0\0\0\0"
    lea_at = code + len(alloc)
    disp = (0x1000 + text - 0x400) - (0x1000 + lea_at - 0x400 + 7)
    lea = b"\x48\x8D\x15" + struct.pack("<i", disp)
    read = b"\x90" * 16 + b"\xC7\x44\x24\x20" + struct.pack("<I", size)
    blob = alloc + lea + read
    dll[code:code + len(blob)] = blob


def make_install(root: Path, blocks, ssq: dict = None, dll_routes: dict = None,
                 dll_supported: bool = True, song_buffer: int = None) -> Path:
    """Create a fake install: startup.arc (+musicdb), gamemdx.dll stand-in, ssq files."""
    (root / "modules").mkdir(parents=True, exist_ok=True)
    (root / "data" / "arc").mkdir(parents=True, exist_ok=True)
    (root / "data" / "mdb_apx" / "ssq").mkdir(parents=True, exist_ok=True)
    (root / "prop").mkdir(parents=True, exist_ok=True)
    (root / "prop" / "filepath.info").write_text("#downcase_path 0\n", encoding="utf-8")
    xml = musicdb(list(FILLER) + list(blocks)).encode("utf-8")
    name = at.MUSICDB_ARC_PATH
    arc = at._pack_arc_like({name: xml}, [name], {name}, b"\x00" * 4, at.MAGIC_ARC)
    (root / "data" / "arc" / "startup.arc").write_bytes(arc)
    for fname, data in (ssq or {}).items():
        (root / "data" / "mdb_apx" / "ssq" / fname).write_bytes(data)
    dll = bytearray(at.SSQ_ROUTING_TABLE_OFFSET + 0x400)
    if dll_supported:
        off = at.SSQ_ROUTING_TABLE_OFFSET
        dll[off:off + 8] = at._SSQ_ROUTING_MARKER
        off += 8
        for bn, nibs in (dll_routes or {}).items():
            dll[off:off + 8] = bn.encode("ascii").ljust(5, b"\x00") + at.encode_routing_nibbles(nibs)
            off += 8
    if song_buffer:
        add_song_buffer_code(dll, song_buffer)
    (root / "modules" / "gamemdx.dll").write_bytes(bytes(dll))
    return root


def target_musicdb(root: Path) -> dict:
    files, _, _, _ = at._parse_arc_like((root / "data" / "arc" / "startup.arc").read_bytes())
    tool = load_tool()
    return tool.parse_music_blocks(files[at.MUSICDB_ARC_PATH].decode("utf-8"))


def ssq_chunks(path: Path):
    """[(type, param, raw_bytes)] for every chunk in an ssq file."""
    data = Path(path).read_bytes()
    out, off = [], 0
    while off + 12 <= len(data):
        length = struct.unpack_from("<I", data, off)[0]
        if length == 0 or length > len(data) - off:
            break
        t, p = struct.unpack_from("<HH", data, off + 4)
        out.append((t, p, data[off:off + length]))
        off += length
    return out


def step_bytes(path: Path) -> dict:
    return {p: raw for t, p, raw in ssq_chunks(path) if t == 3}


def ssq_chunks_bytes(data: bytes):
    return _chunks_of(data)


def _chunks_of(data: bytes):
    out, off = [], 0
    while off + 12 <= len(data):
        length = struct.unpack_from("<I", data, off)[0]
        if length == 0 or length > len(data) - off:
            break
        t, p = struct.unpack_from("<HH", data, off + 4)
        out.append((t, p, data[off:off + length]))
        off += length
    return out


def served_charts(install: Path, bn: str) -> set:
    """Independent oracle: which chart ids the game can actually reach.

    Difficulty slot i is served by abcd.ssq, or by abcd_N.ssq when the
    routing table in gamemdx.dll says N for that slot. A slot serves its
    singles and doubles chart only if the routed file contains them.
    """
    dll = (install / "modules" / "gamemdx.dll").read_bytes()
    route = at.read_routing_table(dll).get(bn)
    nibs = at.decode_routing_nibbles(route[1]) if route else [0] * 6
    ssq_dir = install / "data" / "mdb_apx" / "ssq"
    out = set()
    for i in range(5):
        f = ssq_dir / (f"{bn}.ssq" if nibs[i] == 0 else f"{bn}_{nibs[i]}.ssq")
        if not f.is_file():
            continue
        have = at.parse_ssq_chart_types(f)
        out |= have & {SP[i], DP[i]}
    return out
