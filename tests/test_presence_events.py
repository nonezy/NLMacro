"""Replay file rotation, partial writes and ambiguous Rich Presence sources."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

import biome
import presence


def record(label="Windy", title="Sol's RNG"):
    fields = {"largeImage": {"hoverText": label}, "state": "Equipped Origin"}
    if title is not None:
        fields["smallImage"] = {"hoverText": title}
    return ("[FLog::CreatorOutput] [BloxstrapRPC] "
            + json.dumps({"command": "SetRichPresence", "data": fields}, ensure_ascii=False) + "\n")


class PresenceEvents(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "latest.log"
        self.path.write_text(record())
        self.reader = biome.BiomeLog([self.path])
        self.assertEqual(self.reader.poll(), "WINDY")

    def append(self, text):
        with self.path.open("ab") as stream:
            stream.write(text.encode() if isinstance(text, str) else text)
        return self.reader.poll()

    def test_android_player_and_bare_wrapper_records(self):
        for prefix in ("", "[I/Roblox] ", "[I/Roblox] 2026-12-24T05:33:12.017Z,2.1,ab29,6,Info ",
                       "2026-12-24T05:33:12Z,21,ab29,6 "):
            self.assertEqual(biome.name_from_line(prefix + record("  SAND  storm ", "Sol’s RNG")), "SAND STORM")
            self.assertTrue(presence.creator_record(prefix + record()))
        bare = record("Rainy", None).removeprefix("[FLog::CreatorOutput] ")
        self.assertFalse(presence.creator_record(bare))
        self.assertEqual(self.append(bare), "RAINY")

    def test_chat_cannot_fake_a_known_biome_or_interrupt_a_reader(self):
        for quote in ("[FLog::ExpChat] ", "Player: ", "text [I/Roblox] "):
            self.assertEqual(self.append(quote + record("NORMAL").rstrip()), "WINDY")
            self.assertEqual(self.append("\n"), "WINDY")
        self.assertEqual(self.append('[BloxstrapRPC] {"command":"Other"}\n'), "WINDY")

    def test_unknown_biomes_and_malformed_game_titles_do_not_authorize_items(self):
        for name in ("EVENTNORMAL", "Future biome", "A" * 100, "NORMAL\n", "GLITCHED"):
            reading = self.append(record(name))
            self.assertFalse(biome.allows_items(reading), reading)
        for title in ("Elsewhere", "not Sol's RNG", 0, "Sol's RNG testing", ""):
            self.assertIsNone(self.append(record("NORMAL", title)))
        self.assertIsNone(self.append(record("New realm", None)))
        self.assertEqual(self.append(record("Normal")), "NORMAL")

    def test_incomplete_utf8_never_reuses_previous_permission_or_repeats_events(self):
        self.reader.auras = watch = Mock()
        raw = record("赤い満月").encode()
        split = raw.index("赤".encode()) + 1
        self.assertIsNone(self.append(raw[:split]))
        self.assertIsNone(self.reader.poll())
        watch.presence.assert_not_called()
        self.assertEqual(self.append(raw[split:]), "赤い満月")
        self.assertEqual(self.reader.poll(), "赤い満月")
        watch.presence.assert_called_once()
        self.assertFalse(biome.allows_items(self.reader.current))

    def test_malformed_data_never_keeps_a_previous_permission(self):
        body = record().rstrip()
        for bad in (body + " {}", body[:-2], body.replace('"data":', '"data":0,"data":'),
                    body.replace('"hoverText":', '"hoverText":"Windy","hoverText":'),
                    "[BloxstrapRPC] " + "[" * 1800 + "]" * 1800, "[BloxstrapRPC] null"):
            self.assertIsNone(self.append(bad + "\n"))
            self.assertFalse(self.reader.continuous)
            self.assertEqual(self.append(record()), "WINDY")

    def test_full_rewrite_with_same_inode_and_same_size_is_a_new_source(self):
        self.reader.auras = watch = Mock()
        size = self.path.stat().st_size
        self.path.write_text(record("Rainy"))
        self.assertEqual(self.path.stat().st_size, size)
        self.assertEqual(self.reader.poll(), "RAINY")
        self.assertFalse(self.reader.continuous)
        self.assertFalse(watch.presence.call_args.kwargs["fresh"])
        self.assertEqual(self.reader.poll(), "RAINY")
        self.assertTrue(self.reader.continuous)

    def test_oversized_record_cannot_inject_an_event_across_a_read_boundary(self):
        self.assertIsNone(self.append(b"x" * (presence.LIMIT + 1)))
        self.assertIsNone(self.append(record("NORMAL")))
        self.assertEqual(self.append(record("Rainy")), "RAINY")
        self.assertEqual(self.reader.offset, self.path.stat().st_size)
