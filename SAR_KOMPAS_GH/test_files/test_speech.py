import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from speech import speech_chunks, synthesize, transcribe


class SpeechTests(unittest.TestCase):
    def test_long_speech_is_bounded_and_complete(self):
        text = "Ein kurzer Satz. " + "Ein weiterer Satz mit vielen Worten. " * 30
        chunks = speech_chunks(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 220 for chunk in chunks))
        self.assertEqual(" ".join(chunks), " ".join(text.split()))
    def test_transcription_and_empty_result(self):
        client = Mock()
        client.audio.transcriptions.create.return_value = SimpleNamespace(text="  Hallo  ")
        self.assertEqual(transcribe(client, b"audio"), "Hallo")
        self.assertEqual(client.audio.transcriptions.create.call_args.kwargs["language"], "de")
        client.audio.transcriptions.create.return_value = SimpleNamespace(text=" ")
        self.assertEqual(transcribe(client, b"audio"), "")

    def test_synthesis_format_and_voice(self):
        client = Mock()
        client.audio.speech.create.return_value.content = b"wav"
        self.assertEqual(synthesize(client, "Hallo"), b"wav")
        self.assertEqual(client.audio.speech.create.call_args.kwargs["response_format"], "wav")
        self.assertEqual(client.audio.speech.create.call_args.kwargs["voice"], "nova")
