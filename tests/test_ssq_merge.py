"""Regression tests for split ssq files and for adding a chart to a song that
is already installed. Run with either of:

    python -m unittest discover -s tests -v
    python -m pytest tests

All fixtures are synthetic (see synth.py).
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import synth
from synth import DP, SP, make_install, make_ssq, music_block

tool = synth.load_tool()

ALL5 = [1, 3, 6, 9, 12, 0, 0, 0, 0, 0]          # SP Beginner..Challenge
FOUR = [1, 3, 6, 9, 0, 0, 0, 0, 0, 0]           # SP Beginner..Expert, no Challenge
SPDP = [1, 3, 6, 9, 12, 0, 3, 6, 9, 12]         # SP all five + DP Basic..Challenge
SP4_IDS = [SP[i] for i in range(4)]
SP5_IDS = [SP[i] for i in range(5)]
DP4_IDS = [DP[i] for i in range(1, 5)]


class Base(unittest.TestCase):
    def setUp(self):
        # a space and non-ASCII characters on purpose
        self.tmp = Path(tempfile.mkdtemp(prefix="dp test ü測_"))
        self.logs: list[str] = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def log(self, msg):
        self.logs.append(str(msg))

    def logtext(self):
        return "\n".join(self.logs)

    def src(self, files: dict, blocks=()) -> Path:
        root = self.tmp / "source pack"
        for rel, data in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        if blocks:
            (root / "musicdb.xml").write_text(synth.musicdb(blocks), encoding="utf-8")
        return root

    def scan(self, root):
        return tool.scan_source(root, self.log)

    def import_all(self, install, songs, overwrite=False):
        tool.run_import(install, songs, sorted(songs), self.log, overwrite)


# --------------------------------------------------------------------------
# (a) one song's step data split over several .ssq files
# --------------------------------------------------------------------------
class SplitSsq(Base):
    def test_split_by_play_style_imports_every_chart(self):
        """Singles in abcd.ssq, doubles in abcd_1.ssq (same timing)."""
        src = self.src({"ssq/abcd.ssq": make_ssq(SP5_IDS),
                        "ssq/abcd_1.ssq": make_ssq(DP4_IDS)},
                       [music_block("abcd", 5001, SPDP)])
        install = make_install(self.tmp / "game", [])
        songs = self.scan(src)
        self.import_all(install, songs)
        self.assertNotIn("WARN: ", self.logtext().replace("WARN: no audio", "")
                         .replace("WARN: no jacket", ""))
        served = synth.served_charts(install, "abcd")
        for cid in SP5_IDS + DP4_IDS:
            self.assertIn(cid, served, f"chart 0x{cid:04x} not reachable")

    def test_split_per_difficulty_works_without_dll_routing(self):
        """Each difficulty in its own tier file but identical timing: merged
        into one plain .ssq, so it plays even if gamemdx.dll can't be patched."""
        files = {f"abcd_{i + 1}.ssq": make_ssq([SP[i]]) for i in range(5)}
        src = self.src(files, [music_block("abcd", 5002, ALL5)])
        install = make_install(self.tmp / "game", [], dll_supported=False)
        self.import_all(install, self.scan(src))
        plain = install / "data/mdb_apx/ssq/abcd.ssq"
        self.assertTrue(plain.is_file())
        self.assertEqual(set(synth.step_bytes(plain)), set(SP5_IDS))

    def test_same_song_in_two_folders_is_merged_not_dropped(self):
        """abcd.ssq in two sub-folders, one holding the older charts and one
        holding only a newer Challenge chart."""
        src = self.src({"base/abcd.ssq": make_ssq(SP4_IDS),
                        "update/abcd.ssq": make_ssq([SP[4]])},
                       [music_block("abcd", 5003, ALL5)])
        songs = self.scan(src)
        merged = set()
        for p in songs["abcd"].ssq_files.values():
            merged |= tool.add_song.parse_ssq_chart_types(p)
        self.assertEqual(merged, set(SP5_IDS))

    def test_different_timing_tiers_are_kept_as_tiers(self):
        """A real special-ssq song (Challenge has different timing) must still
        be imported as tier files plus a routing entry."""
        src = self.src({"abcd.ssq": make_ssq(SP4_IDS),
                        "abcd_5.ssq": make_ssq([SP[4]], stop_ms=250)},
                       [music_block("abcd", 5004, ALL5)])
        install = make_install(self.tmp / "game", [])
        songs = self.scan(src)
        self.assertEqual(songs["abcd"].tiers, [5])
        self.import_all(install, songs)
        routes = tool.add_song.read_routing_table((install / "modules/gamemdx.dll").read_bytes())
        self.assertEqual(tool.add_song.decode_routing_nibbles(routes["abcd"][1])[:5], [0, 0, 0, 0, 5])

    def test_unrecognised_ssq_names_are_reported(self):
        src = self.src({"abcd.ssq": make_ssq(SP4_IDS), "abcd_ex.ssq": make_ssq([SP[4]])},
                       [music_block("abcd", 5005, ALL5)])
        self.scan(src)
        self.assertIn("abcd_ex.ssq", self.logtext())


# --------------------------------------------------------------------------
# (b) song already installed, source only adds a Challenge chart
# --------------------------------------------------------------------------
class AddChartToExistingSong(Base):
    def existing_install(self, **kw):
        self.orig = make_ssq(SP4_IDS, tag=7)
        return make_install(self.tmp / "game", [music_block("abcd", 4242, FOUR, title="Kept Title")],
                            ssq={"abcd.ssq": self.orig}, **kw)

    def check_merged(self, install):
        txt = self.logtext()
        self.assertNotIn("SKIP: 'abcd'", txt)
        served = synth.served_charts(install, "abcd")
        self.assertEqual(set(served) & set(SP5_IDS), set(SP5_IDS))
        # the four charts that were there are byte-for-byte unchanged
        plain = install / "data/mdb_apx/ssq/abcd.ssq"
        orig = {p: raw for t, p, raw in synth.ssq_chunks_bytes(self.orig) if t == 3}
        now = synth.step_bytes(plain)
        for cid in SP4_IDS:
            self.assertEqual(now[cid], orig[cid])
        block = synth.target_musicdb(install)["abcd"]
        self.assertEqual(tool.parse_difflv(block)[:5], [1, 3, 6, 9, 12])
        self.assertIn("<title>Kept Title</title>", block)
        self.assertIn("0 0 0 0 0 -1 -1 -1 -1 -1", block)   # limited_ary opened for Challenge

    def test_challenge_only_plain_ssq_is_merged(self):
        install = self.existing_install()
        src = self.src({"abcd.ssq": make_ssq([SP[4]], tag=9)},
                       [music_block("abcd", 4242, ALL5, title="Source Title")])
        self.import_all(install, self.scan(src))
        self.check_merged(install)

    def test_challenge_only_tier_file_is_merged(self):
        install = self.existing_install()
        src = self.src({"abcd_5.ssq": make_ssq([SP[4]], tag=9)}, [music_block("abcd", 4242, ALL5)])
        self.import_all(install, self.scan(src))
        self.check_merged(install)

    def test_full_updated_file_only_adds_the_new_chart(self):
        install = self.existing_install()
        src = self.src({"abcd.ssq": make_ssq(SP5_IDS, tag=9)}, [music_block("abcd", 4242, ALL5)])
        self.import_all(install, self.scan(src))
        self.check_merged(install)

    def test_challenge_without_source_musicdb_still_added(self):
        install = self.existing_install()
        src = self.src({"abcd.ssq": make_ssq([SP[4]], tag=9)})
        self.import_all(install, self.scan(src))
        served = synth.served_charts(install, "abcd")
        self.assertIn(SP[4], served)
        self.assertNotEqual(tool.parse_difflv(synth.target_musicdb(install)["abcd"])[4], 0)

    def test_challenge_with_different_timing_goes_to_a_tier_file(self):
        install = self.existing_install()
        src = self.src({"abcd.ssq": make_ssq([SP[4]], stop_ms=300, tag=9)},
                       [music_block("abcd", 4242, ALL5)])
        self.import_all(install, self.scan(src))
        self.assertEqual((install / "data/mdb_apx/ssq/abcd.ssq").read_bytes(), self.orig)
        tier = install / "data/mdb_apx/ssq/abcd_5.ssq"
        self.assertEqual(set(synth.step_bytes(tier)), {SP[4]})
        routes = tool.add_song.read_routing_table((install / "modules/gamemdx.dll").read_bytes())
        self.assertEqual(tool.add_song.decode_routing_nibbles(routes["abcd"][1])[:5], [0, 0, 0, 0, 5])
        self.assertEqual(tool.parse_difflv(synth.target_musicdb(install)["abcd"])[4], 12)

    def test_different_timing_without_dll_support_changes_nothing(self):
        install = self.existing_install(dll_supported=False)
        before_arc = (install / "data/arc/startup.arc").read_bytes()
        src = self.src({"abcd.ssq": make_ssq([SP[4]], stop_ms=300, tag=9)},
                       [music_block("abcd", 4242, ALL5)])
        self.import_all(install, self.scan(src))
        self.assertEqual((install / "data/mdb_apx/ssq/abcd.ssq").read_bytes(), self.orig)
        self.assertFalse((install / "data/mdb_apx/ssq/abcd_5.ssq").exists())
        self.assertEqual((install / "data/arc/startup.arc").read_bytes(), before_arc)
        self.assertIn("Challenge", self.logtext().title())

    def test_nothing_new_is_still_skipped(self):
        install = self.existing_install()
        src = self.src({"abcd.ssq": make_ssq(SP4_IDS, tag=9)}, [music_block("abcd", 4242, FOUR)])
        self.import_all(install, self.scan(src))
        self.assertEqual((install / "data/mdb_apx/ssq/abcd.ssq").read_bytes(), self.orig)
        self.assertIn("already has every chart", self.logtext())

    def test_existing_tiered_song_gets_challenge_tier(self):
        """Target already uses tier files + routing; adding Challenge must keep
        the other routes."""
        orig1 = make_ssq([SP[0], SP[1]], stop_ms=10)
        orig3 = make_ssq([SP[2], SP[3]], stop_ms=20)
        install = make_install(self.tmp / "game", [music_block("abcd", 4242, FOUR)],
                               ssq={"abcd_1.ssq": orig1, "abcd_3.ssq": orig3},
                               dll_routes={"abcd": [1, 1, 3, 3, 0, 0]})
        src = self.src({"abcd_5.ssq": make_ssq([SP[4]], stop_ms=30)}, [music_block("abcd", 4242, ALL5)])
        self.import_all(install, self.scan(src))
        routes = tool.add_song.read_routing_table((install / "modules/gamemdx.dll").read_bytes())
        # Beginner..Expert keep their routes; Challenge is reachable (here via
        # the plain abcd.ssq its slot already pointed at, so no new route)
        self.assertEqual(tool.add_song.decode_routing_nibbles(routes["abcd"][1])[:4], [1, 1, 3, 3])
        self.assertEqual(synth.served_charts(install, "abcd"), set(SP5_IDS))
        self.assertEqual((install / "data/mdb_apx/ssq/abcd_1.ssq").read_bytes(), orig1)
        self.assertEqual((install / "data/mdb_apx/ssq/abcd_3.ssq").read_bytes(), orig3)

    def test_tiered_slot_with_different_timing_gets_new_route(self):
        orig1 = make_ssq([SP[0], SP[1]], stop_ms=10)
        orig3 = make_ssq([SP[2], SP[3]], stop_ms=20)
        install = make_install(self.tmp / "game", [music_block("abcd", 4242, FOUR)],
                               ssq={"abcd_1.ssq": orig1, "abcd_3.ssq": orig3},
                               dll_routes={"abcd": [1, 1, 3, 3, 3, 0]})
        src = self.src({"abcd.ssq": make_ssq([SP[4]], stop_ms=30)}, [music_block("abcd", 4242, ALL5)])
        self.import_all(install, self.scan(src))
        routes = tool.add_song.read_routing_table((install / "modules/gamemdx.dll").read_bytes())
        self.assertEqual(tool.add_song.decode_routing_nibbles(routes["abcd"][1])[:5], [1, 1, 3, 3, 5])
        self.assertEqual(synth.served_charts(install, "abcd"), set(SP5_IDS))
        self.assertEqual((install / "data/mdb_apx/ssq/abcd_3.ssq").read_bytes(), orig3)

    def test_overwrite_ticked_still_replaces(self):
        """Old behaviour kept when the user asks for it."""
        install = self.existing_install()
        new = make_ssq(SP5_IDS, tag=9)
        src = self.src({"abcd.ssq": new}, [music_block("abcd", 4242, ALL5, title="Source Title")])
        self.import_all(install, self.scan(src), overwrite=True)
        self.assertEqual((install / "data/mdb_apx/ssq/abcd.ssq").read_bytes(), new)
        self.assertIn("<title>Source Title</title>", synth.target_musicdb(install)["abcd"])


# --------------------------------------------------------------------------
# same class: template writer must not throw away existing entries
# --------------------------------------------------------------------------
class TemplateKeepsEntries(Base):
    def test_template_appends_to_existing_musicdb(self):
        src = self.src({"abcd.ssq": make_ssq(SP4_IDS), "efgh.ssq": make_ssq(SP4_IDS)},
                       [music_block("abcd", 5100, FOUR)])
        install = make_install(self.tmp / "game", [])
        songs = self.scan(src)
        self.assertIsNotNone(songs["abcd"].entry_xml)
        tool.write_musicdb_template(src, songs, install, self.log)
        again = self.scan(src)
        self.assertIsNotNone(again["abcd"].entry_xml, "existing entry was thrown away")
        self.assertIsNotNone(again["efgh"].entry_xml)


class SameFolderGuard(Base):
    def test_game_folder_is_refused_as_its_own_source(self):
        install = self.tmp / "game"
        make_install(install, [music_block("abcd", 1000, ALL5)],
                     ssq={"abcd.ssq": make_ssq(SP5_IDS)})
        for src in (install, self.tmp, install / "data", install / "data" / "mdb_apx" / "ssq"):
            self.assertTrue(tool.source_overlaps_install(src, install), src)
        other = self.tmp / "source pack"
        other.mkdir()
        self.assertFalse(tool.source_overlaps_install(other, install))
        self.assertFalse(tool.source_overlaps_install(install / "new songs", install))

    def test_importing_a_game_into_itself_changes_nothing(self):
        install = self.tmp / "game"
        make_install(install, [music_block("abcd", 1000, ALL5)],
                     ssq={"abcd.ssq": make_ssq(SP5_IDS)})
        before = {p: p.read_bytes() for p in install.rglob("*") if p.is_file()}
        songs = self.scan(install)
        self.import_all(install, songs, overwrite=True)
        after = {p: p.read_bytes() for p in install.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertIn("Nothing was imported", self.logtext())


class TemplateSeries(Base):
    def test_invented_entry_uses_the_games_own_highest_series(self):
        install = self.tmp / "game"
        block = music_block("abcd", 1000, ALL5).replace(
            '<series __type="u8">21</series>', '<series __type="u8">22</series>')
        make_install(install, [block], ssq={"abcd.ssq": make_ssq(SP5_IDS)})
        self.assertEqual(tool.target_series(install, self.log), 22)
        src = self.src({"wxyz.ssq": make_ssq(SP5_IDS)})
        songs = self.scan(src)
        tool.write_musicdb_template(src, songs, install, self.log)
        text = (src / "musicdb.xml").read_text(encoding="utf-8")
        self.assertIn('<series __type="u8">22</series>', text)


class FilepathInfo(Base):
    def _fp(self, install):
        return install / "prop" / "filepath.info"

    def test_adding_a_line_keeps_line_endings_blank_lines_and_counts_by_one(self):
        install = make_install(self.tmp / "game", [])
        self._fp(install).write_bytes(b"#downcase_path 2\r\ndata/a.arc\r\n\r\ndata/b.arc\r\n")
        added = synth.at.update_filepath_info(install, ["data/c.arc", "data/a.arc"])
        self.assertEqual(added, 1)
        self.assertEqual(self._fp(install).read_bytes(),
                         b"#downcase_path 3\r\ndata/a.arc\r\n\r\ndata/b.arc\r\ndata/c.arc\r\n")

    def test_nothing_to_add_leaves_the_file_byte_identical(self):
        install = make_install(self.tmp / "game", [])
        raw = b"#downcase_path 7\r\ndata/a.arc\r\n\r\n"
        self._fp(install).write_bytes(raw)
        self.assertEqual(synth.at.update_filepath_info(install, ["data/a.arc"]), 0)
        self.assertEqual(self._fp(install).read_bytes(), raw)

    def test_header_is_not_repaired_when_blank_lines_make_the_count_unclear(self):
        install = make_install(self.tmp / "game", [])
        raw = b"#downcase_path 2\ndata/a.arc\n\ndata/b.arc\n"
        self._fp(install).write_bytes(raw)
        self.assertFalse(synth.at.repair_filepath_info_header(install))
        self.assertEqual(self._fp(install).read_bytes(), raw)

    def test_plainly_wrong_header_is_repaired_keeping_line_endings(self):
        install = make_install(self.tmp / "game", [])
        self._fp(install).write_bytes(b"#downcase_path 9\r\ndata/a.arc\r\ndata/b.arc\r\n")
        self.assertTrue(synth.at.repair_filepath_info_header(install))
        self.assertEqual(self._fp(install).read_bytes(),
                         b"#downcase_path 2\r\ndata/a.arc\r\ndata/b.arc\r\n")


class SongListSize(Base):
    def _big_blocks(self, n):
        pad = "x" * 2000
        return [music_block(f"b{i:03d}", 2000 + i, FOUR, title=pad) for i in range(n)]

    def _grow(self, install, ask=None):
        src = self.src({"wxyz.ssq": make_ssq(SP4_IDS)},
                       [music_block("wxyz", 5100, FOUR, title="y" * 300000)])
        tool.run_import(install, self.scan(src), ["wxyz"], self.log, False, ask)
        return synth.target_musicdb(install)

    def _arc(self, install):
        return (install / "data" / "arc" / "startup.arc").read_bytes()

    def _dll(self, install):
        return (install / "modules" / "gamemdx.dll").read_bytes()

    def test_full_song_list_is_left_alone_when_nobody_can_answer(self):
        install = make_install(self.tmp / "game", self._big_blocks(220), song_buffer=0x100000)
        arc, dll = self._arc(install), self._dll(install)
        self.assertLess(len(arc), 1024 * 1024)
        self._grow(install)
        self.assertEqual(self._arc(install), arc)
        self.assertEqual(self._dll(install), dll)
        self.assertIn("STOPPED", self.logtext())

    def test_answering_no_changes_nothing(self):
        install = make_install(self.tmp / "game", self._big_blocks(220), song_buffer=0x100000)
        arc, dll = self._arc(install), self._dll(install)
        asked = []
        self._grow(install, lambda q: asked.append(q) or False)
        self.assertEqual(len(asked), 1)
        self.assertEqual(self._arc(install), arc)
        self.assertEqual(self._dll(install), dll)

    def test_answering_yes_raises_the_limit_and_imports(self):
        install = make_install(self.tmp / "game", self._big_blocks(220), song_buffer=0x100000)
        dll = self._dll(install)
        self.assertIn("wxyz", self._grow(install, lambda q: True))
        new = self._dll(install)
        self.assertEqual(synth.at.read_musicdb_buffer_size(new), 0x400000)
        self.assertEqual(len([i for i in range(len(dll)) if dll[i] != new[i]]), 2)
        bak = install / "modules" / ("gamemdx.dll" + tool.BACKUP_SUFFIX)
        self.assertEqual(bak.read_bytes(), dll)

    def test_already_raised_game_imports_without_asking(self):
        install = make_install(self.tmp / "game", self._big_blocks(220), song_buffer=0x400000)
        asked = []
        self.assertIn("wxyz", self._grow(install, lambda q: asked.append(q) or True))
        self.assertEqual(asked, [])

    def test_unrecognised_dll_is_never_patched(self):
        install = make_install(self.tmp / "game", self._big_blocks(220))
        arc, dll = self._arc(install), self._dll(install)
        asked = []
        self._grow(install, lambda q: asked.append(q) or True)
        self.assertEqual(asked, [])
        self.assertEqual(self._arc(install), arc)
        self.assertEqual(self._dll(install), dll)


class SongTableSort(unittest.TestCase):
    ROWS = [("[ ]", "zeta", "B song", "-", "yes", "yes", "new"),
            ("[x]", "alfa", "c song", "-", "no", "yes", "in target (adds only missing charts)"),
            ("[ ]", "mike", "A song", "-", "yes", "no", "new"),
            ("[ ]", "beta", "d song", "-", "yes", "yes", "in target (adds only missing charts)")]

    def names(self, col, desc=False):
        return [r[1] for r in tool.sort_song_rows(self.ROWS, col, desc)]

    def test_status_groups_new_and_in_target(self):
        self.assertEqual(self.names(6), ["alfa", "beta", "mike", "zeta"])
        self.assertEqual(self.names(6, True), ["mike", "zeta", "alfa", "beta"])

    def test_title_and_ticked_columns(self):
        self.assertEqual(self.names(2), ["mike", "zeta", "alfa", "beta"])
        self.assertEqual(self.names(0, True)[0], "alfa")


if __name__ == "__main__":
    unittest.main()
