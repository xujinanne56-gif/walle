import math
import struct
import unittest

from probes.audio_format import pcm16_frames, resample_16k, summary


class AudioFormatTests(unittest.TestCase):
    def test_packet_and_sample_boundaries_are_independent(self):
        pcm = bytes(range(256)) * 9
        for rate, size in ((24000, 960), (16000, 640)):
            with self.subTest(rate=rate):
                chunks = (pcm[i : i + 7] for i in range(0, len(pcm), 7))
                frames = list(pcm16_frames(chunks, rate))
                self.assertEqual(frames, [pcm[i : i + size] for i in range(0, len(pcm), size)])

    def test_flush_and_empty_packets(self):
        self.assertEqual(list(pcm16_frames([b"", b"\x01", b"", b"\x00"])), [b"\x01\x00"])
        self.assertEqual(list(pcm16_frames([b""])), [])
        self.assertEqual(list(pcm16_frames([bytes(960)])), [bytes(960)])
        with self.assertRaises(ValueError):
            list(pcm16_frames([bytes(960)], rate=0))

    def test_reject_file_headers_across_packets_and_dangling_byte(self):
        for bad in (b"RIFF1234WAVE", b"OggS", b"fLaC", b"ID3\x04", bytes(961)):
            with self.subTest(header=bad[:4]):
                with self.assertRaises(ValueError):
                    list(pcm16_frames([bad[:1], bad[1:]]))
                with self.assertRaises(ValueError):
                    resample_16k(bad)
                with self.assertRaises(ValueError):
                    summary(bad)

    def test_summary_is_numeric_little_endian_and_counts_tail(self):
        pcm = struct.pack("<hh", -32768, 10) + bytes(956)
        self.assertEqual(summary(pcm), {"samples": 480, "peak": 32768, "duration_ms": 20})
        self.assertEqual(summary(b""), {"samples": 0, "peak": 0, "duration_ms": 0})
        self.assertAlmostEqual(summary(b"\x01\x00")["duration_ms"], 1 / 24, places=3)

    def test_resample_keeps_duration_dc_and_speech_band(self):
        self.assertEqual(resample_16k(b""), b"")
        self.assertEqual(
            resample_16k(struct.pack("<h", -1234) * 480), struct.pack("<h", -1234) * 320
        )
        for hz in (1000, 10500):
            signal = [round(12000 * math.sin(2 * math.pi * hz * i / 24000)) for i in range(2400)]
            out = resample_16k(struct.pack("<2400h", *signal))
            samples = struct.unpack("<1600h", out)
            for i in range(32, len(samples) - 32):
                target = 12000 * math.sin(2 * math.pi * hz * i / 16000) if hz == 1000 else 0
                self.assertAlmostEqual(samples[i], target, delta=100)
