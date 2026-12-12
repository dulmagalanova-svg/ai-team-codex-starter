import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.voice import GroqTranscriber, _multipart_request


class VoiceTest(unittest.TestCase):
    def test_live_request_uses_named_user_agent(self):
        captured = []

        def urlopen(request, timeout):
            captured.append((request, timeout))
            return io.BytesIO(b'{"text":"ok"}')

        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / "voice.ogg"
            audio.write_bytes(b"audio")
            with patch("src.voice.urllib.request.urlopen", side_effect=urlopen):
                payload = _multipart_request("gsk_test_key", audio, "model")

        self.assertEqual({"text": "ok"}, payload)
        self.assertEqual("ai-marketer-mini-starter/1.0", captured[0][0].get_header("User-agent"))
        self.assertEqual(90, captured[0][1])

    def test_transcriber_uses_whisper_and_returns_text(self):
        calls = []

        def request(api_key, path, model):
            calls.append((api_key, path.name, model))
            return {"text": "Распознанный текст"}

        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / "voice.oga"
            audio.write_bytes(b"audio")
            result = GroqTranscriber("gsk_test_key", request=request).transcribe(audio)
        self.assertEqual("Распознанный текст", result)
        self.assertEqual(
            [("gsk_test_key", "voice.oga", "whisper-large-v3-turbo")], calls
        )

    def test_empty_transcript_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / "voice.oga"
            audio.write_bytes(b"audio")
            transcriber = GroqTranscriber(
                "gsk_test_key", request=lambda *_: {"text": "   "}
            )
            with self.assertRaises(RuntimeError):
                transcriber.transcribe(audio)


if __name__ == "__main__":
    unittest.main()
