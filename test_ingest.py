from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from botocore.exceptions import ClientError

import ingest


class TestImport(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def sample(self, size, rate):
        src = self.root / "synthetic.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        f"color=blue:size={size}:rate={rate}:duration=1",
                        "-f", "lavfi", "-i", "anullsrc=d=1", "-c:v", "libx264",
                        "-c:a", "aac", str(src)], check=True)
        return src

    def test_catalog(self):
        self.assertEqual(sorted(ingest.SOURCES), list(range(2019, 2026)))
        for row in ingest.SOURCES.values():
            start, end = row["window_s"]
            self.assertTrue(0 <= start < end <= row["duration_s"])

    def test_preview_rejected(self):
        with self.assertRaisesRegex(ValueError, "720p"):
            ingest.inspect(self.sample("320x180", 2))

    def test_remux(self):
        src = self.sample("1280x720", 30)
        video, meta = ingest.prepare(ingest.SOURCES[2022], src, self.root)
        self.assertEqual(json.loads(meta.read_text())["sha256"], ingest.sha(video))
        self.assertEqual(json.loads(meta.read_text())["fps"], 30)
        streams = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=codec_type", "-of", "csv=p=0", str(video)])
        self.assertEqual(streams.strip(), b"video")

    def test_upload_and_repeat(self):
        file = self.root / "metadata.json"
        file.write_text("{}")
        client = Mock()
        found = {"ContentLength": 2, "Metadata": {"sha256": ingest.sha(file)}}
        missing = ClientError({"Error": {"Code": "404"},
            "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        client.head_object.side_effect = [missing, found, found]
        for _ in range(2):
            ingest.upload(client, "test", file, self.root)
        client.put_object.assert_called_once()
        self.assertEqual(client.put_object.call_args.kwargs["IfNoneMatch"], "*")

    def test_remote_conflict(self):
        file = self.root / "video.mp4"
        file.write_bytes(b"x")
        client = Mock()
        client.head_object.return_value = {"ContentLength": 1, "Metadata": {}}
        with self.assertRaisesRegex(ValueError, "Conflito"):
            ingest.upload(client, "test", file, self.root)
        client.put_object.assert_not_called()
