import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from repostshield.cli import main


class CliTests(unittest.TestCase):
    def test_keygen_protect_verify(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            input_path = root / "input.png"
            output_path = root / "protected.jpg"
            rng = np.random.default_rng(5)
            Image.fromarray(rng.integers(0, 256, (256, 256, 3), dtype=np.uint8)).save(input_path)
            prefix = root / "creator"
            self.assertEqual(main(["keygen", "--out", str(prefix)]), 0)
            self.assertEqual(main([
                "protect", str(input_path), str(output_path),
                "--fingerprint-key", str(root/"creator.fingerprint.key"),
                "--signing-key", str(root/"creator.private.pem"),
                "--work-id", "cli-work", "--creator", "Creator",
            ]), 0)
            self.assertEqual(main([
                "verify", str(output_path), f"{output_path}.repost.json",
                "--fingerprint-key", str(root/"creator.fingerprint.key"),
                "--geometry-search",
            ]), 0)
            self.assertEqual(main([
                "verify-claim", f"{output_path}.repost.json",
            ]), 0)
            with self.assertRaises(SystemExit):
                main(["keygen", "--out", str(prefix)])

    def test_animated_input_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory); prefix = root / "creator"
            frames = [Image.new("RGB", (128, 128), color) for color in ("red", "blue")]
            animated = root / "animated.gif"
            frames[0].save(animated, save_all=True, append_images=frames[1:], duration=20, loop=0)
            main(["keygen", "--out", str(prefix)])
            with self.assertRaises(SystemExit):
                main([
                    "protect", str(animated), str(root/"output.png"),
                    "--fingerprint-key", str(root/"creator.fingerprint.key"),
                    "--signing-key", str(root/"creator.private.pem"),
                    "--work-id", "animated", "--creator", "Creator",
                ])

    def test_protect_rejects_output_input_collision_even_with_force(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory); prefix = root / "creator"
            image_path = root / "input.png"
            Image.new("RGB", (128, 128), "white").save(image_path)
            main(["keygen", "--out", str(prefix)])
            with self.assertRaises(SystemExit):
                main([
                    "protect", str(image_path), str(image_path),
                    "--fingerprint-key", str(root/"creator.fingerprint.key"),
                    "--signing-key", str(root/"creator.private.pem"),
                    "--work-id", "collision", "--creator", "Creator", "--force",
                ])

    def test_invalid_claim_skips_pixel_verification(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()) as output:
            root = Path(directory); prefix = root / "creator"
            image_path = root / "input.png"; claim_path = root / "bad.json"
            Image.new("RGB", (128, 128), "white").save(image_path)
            claim_path.write_text('{"claim": {}, "signature": {}}', encoding="utf-8")
            main(["keygen", "--out", str(prefix)])
            self.assertEqual(main([
                "verify", str(image_path), str(claim_path),
                "--fingerprint-key", str(root/"creator.fingerprint.key"),
            ]), 1)
            self.assertIn('"fingerprint_checked": false', output.getvalue())


if __name__ == "__main__": unittest.main()
