import gzip
import io
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NORMALIZER = ROOT / "tools" / "normalize_sdist.py"


class ReproducibleSdistTests(unittest.TestCase):
    def test_gzip_timestamp_is_normalized(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.tar.gz"
            second = Path(directory) / "second.tar.gz"
            for path, timestamp in ((first, 1), (second, 2)):
                payload = io.BytesIO()
                with tarfile.open(fileobj=payload, mode="w") as archive:
                    info = tarfile.TarInfo("example/file.txt")
                    info.size = len(b"same payload")
                    info.mtime = timestamp
                    archive.addfile(info, io.BytesIO(b"same payload"))
                path.write_bytes(
                    gzip.compress(payload.getvalue(), mtime=timestamp))
            for path in (first, second):
                subprocess.run(
                    [sys.executable, str(NORMALIZER), str(path), "--epoch", "100"],
                    check=True,
                )
            self.assertEqual(first.read_bytes(), second.read_bytes())


if __name__ == "__main__":
    unittest.main()
