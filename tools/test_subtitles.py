"""
test_subtitles.py — Unit tests for subtitles module (stdlib unittest, no deps).
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import subtitles


class TestFormatSrtTimestamp(unittest.TestCase):
    """Tests for format_srt_timestamp."""

    def test_zero(self):
        self.assertEqual(subtitles.format_srt_timestamp(0), "00:00:00,000")

    def test_fractional_seconds(self):
        self.assertEqual(subtitles.format_srt_timestamp(15.351), "00:00:15,351")

    def test_hour_minute_second(self):
        self.assertEqual(subtitles.format_srt_timestamp(3661.5), "01:01:01,500")

    def test_negative_clamps_to_zero(self):
        self.assertEqual(subtitles.format_srt_timestamp(-5.0), "00:00:00,000")


class TestSplitTextIntoCues(unittest.TestCase):
    """Tests for split_text_into_cues."""

    def test_empty_input(self):
        self.assertEqual(subtitles.split_text_into_cues(""), [])
        self.assertEqual(subtitles.split_text_into_cues("   "), [])

    def test_short_text_single_cue(self):
        text = "Uma frase curta."
        result = subtitles.split_text_into_cues(text)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], text)

    def test_never_exceeds_max_chars(self):
        text = (
            "O materialismo dialético é a filosofia do marxismo. "
            "Ele fornece uma compreensão científica do mundo natural e social. "
            "A dialética estuda as leis gerais do movimento e desenvolvimento "
            "da natureza, da sociedade e do pensamento humano."
        )
        max_chars = 84
        cues = subtitles.split_text_into_cues(text, max_chars)
        for cue in cues:
            self.assertLessEqual(len(cue), max_chars, f"Cue exceeds max: '{cue}'")

    def test_all_words_preserved(self):
        text = "Primeira frase. Segunda frase com mais palavras! Terceira?"
        cues = subtitles.split_text_into_cues(text)
        original_words = set(text.split())
        result_words = set(" ".join(cues).split())
        # All original words should be present (punctuation attached)
        for word in original_words:
            self.assertTrue(
                any(word in cue for cue in cues),
                f"Word '{word}' lost in splitting"
            )

    def test_long_sentence_gets_split(self):
        # A single sentence over 84 chars
        long_sent = (
            "Esta é uma sentença extremamente longa que ultrapassa o limite "
            "de oitenta e quatro caracteres e precisa ser dividida em partes menores."
        )
        self.assertGreater(len(long_sent), 84)
        cues = subtitles.split_text_into_cues(long_sent, max_chars=84)
        self.assertGreater(len(cues), 1)
        for cue in cues:
            self.assertLessEqual(len(cue), 84)

    def test_newlines_normalized(self):
        text = "Primeira linha.\nSegunda linha.\n\nTerceira linha."
        cues = subtitles.split_text_into_cues(text)
        for cue in cues:
            self.assertNotIn("\n", cue)


class TestWrapCueLines(unittest.TestCase):
    """Tests for wrap_cue_lines."""

    def test_short_cue_unchanged(self):
        cue = "Texto curto"
        self.assertEqual(subtitles.wrap_cue_lines(cue), cue)

    def test_long_cue_wrapped_to_two_lines(self):
        cue = "O materialismo dialético é a filosofia do marxismo e sua base teórica."
        result = subtitles.wrap_cue_lines(cue, max_line_chars=42)
        lines = result.split("\n")
        self.assertLessEqual(len(lines), 2)


class TestSegmentToCues(unittest.TestCase):
    """Tests for segment_to_cues with a realistic Portuguese paragraph."""

    SAMPLE_SEGMENT = {
        "start": 110.0,
        "end": 127.0,
        "text": (
            "A história de todas as sociedades até hoje existentes é a história "
            "das lutas de classes. Homem livre e escravo, patrício e plebeu, "
            "senhor feudal e servo, mestre de corporação e companheiro, em resumo, "
            "opressores e oprimidos, em constante oposição, têm vivido numa guerra "
            "ininterrupta, ora franca, ora disfarçada; uma guerra que terminou "
            "sempre ou pela transformação revolucionária da sociedade inteira, "
            "ou pela destruição das duas classes em conflito."
        ),
    }

    def test_timing_within_bounds(self):
        cues = subtitles.segment_to_cues(self.SAMPLE_SEGMENT)
        self.assertGreater(len(cues), 1)
        self.assertAlmostEqual(cues[0]["start"], 110.0, places=3)
        self.assertAlmostEqual(cues[-1]["end"], 127.0, places=3)

    def test_contiguous_and_monotonic(self):
        cues = subtitles.segment_to_cues(self.SAMPLE_SEGMENT)
        for i in range(1, len(cues)):
            self.assertAlmostEqual(cues[i]["start"], cues[i - 1]["end"], places=6)
            self.assertGreater(cues[i]["end"], cues[i]["start"])

    def test_proportional_duration(self):
        cues = subtitles.segment_to_cues(self.SAMPLE_SEGMENT)
        # Longer cues should have longer duration (roughly)
        durations = [(cue["end"] - cue["start"]) for cue in cues]
        chars = [len(cue["text"].replace("\n", " ")) for cue in cues]
        # Check correlation: longer text -> longer duration
        for i in range(len(cues) - 1):
            if chars[i] > chars[i + 1] * 1.5:
                self.assertGreater(durations[i], durations[i + 1] * 0.5)

    def test_empty_segment(self):
        self.assertEqual(subtitles.segment_to_cues({"start": 0, "end": 5, "text": ""}), [])


class TestTimestampsToSrt(unittest.TestCase):
    """Tests for timestamps_to_srt."""

    def test_empty_segments(self):
        self.assertEqual(subtitles.timestamps_to_srt([]), "")

    def test_valid_srt_structure(self):
        segments = [
            {"start": 0.0, "end": 5.0, "text": "Primeira frase do episódio."},
            {"start": 5.0, "end": 12.0, "text": "Segunda frase com mais conteúdo para testar."},
        ]
        srt = subtitles.timestamps_to_srt(segments)
        self.assertTrue(srt.endswith("\n"))

        # Check sequential indices
        lines = srt.strip().split("\n")
        indices = [l for l in lines if l.strip().isdigit()]
        self.assertEqual(indices[0], "1")
        self.assertEqual(indices[1], "2")

        # Check timestamp format
        import re
        ts_pattern = r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}"
        ts_lines = [l for l in lines if "-->" in l]
        for ts_line in ts_lines:
            self.assertRegex(ts_line, ts_pattern)

    def test_segments_with_empty_text_skipped(self):
        segments = [
            {"start": 0.0, "end": 5.0, "text": ""},
            {"start": 5.0, "end": 10.0, "text": "Conteúdo real."},
        ]
        srt = subtitles.timestamps_to_srt(segments)
        self.assertIn("1\n", srt)
        self.assertNotIn("2\n", srt.split("Conteúdo")[0])


class TestLoadSegments(unittest.TestCase):
    """Tests for load_segments."""

    def test_missing_file(self):
        self.assertEqual(subtitles.load_segments("/nonexistent/path.json"), [])

    def test_malformed_json(self):
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        tmp.write("not json{{{")
        tmp.close()
        self.assertEqual(subtitles.load_segments(tmp.name), [])
        os.unlink(tmp.name)

    def test_valid_file(self):
        data = {"segments": [{"start": 0, "end": 5, "text": "Hello"}]}
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        json.dump(data, tmp)
        tmp.close()
        result = subtitles.load_segments(tmp.name)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["text"], "Hello")
        os.unlink(tmp.name)


if __name__ == "__main__":
    unittest.main()
