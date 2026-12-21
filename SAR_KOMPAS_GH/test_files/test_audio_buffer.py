from io import BytesIO
import unittest
import numpy as np
import soundfile as sf
from speech import join_audio


def wav(samples, rate=1000):
    buffer = BytesIO()
    sf.write(buffer, samples, rate, format="WAV", subtype="FLOAT")
    return buffer.getvalue()


class BufferedAudioTests(unittest.TestCase):
    def test_boundaries_trimmed_without_cutting_internal_pause(self):
        content = np.concatenate([np.full(100, .1), np.zeros(500), np.full(100, .1)])
        source = wav(np.concatenate([np.zeros(1000), content, np.zeros(1000)]))
        result = join_audio([source, source])
        samples, rate = sf.read(BytesIO(result))
        self.assertEqual(rate, 1000)
        self.assertEqual(len(samples), 1880)
        np.testing.assert_allclose(samples[120:820], content)

    def test_single_part_ends_with_fade_out(self):
        samples, _ = sf.read(BytesIO(join_audio([wav(np.full(1000, .5))])))
        self.assertAlmostEqual(samples[0], .5, places=5)
        self.assertEqual(samples[-1], 0)

    def test_mismatched_sample_rates_rejected(self):
        with self.assertRaises(RuntimeError):
            join_audio([wav(np.ones(10)), wav(np.ones(10), rate=2000)])
