import io
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from repostshield.fingerprint import (
    _centered_projective_matrix, _normalize_rgb, _projective_transform,
    embed_fingerprint, verify_fingerprint,
)


def sample(seed=1, size=256):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:size, :size]
    rgb = np.stack([100 + 60*np.sin(x/15), 130 + 50*np.cos(y/19),
                    125 + 45*np.sin((x+y)/23)], axis=-1)
    rgb += rng.normal(0, 12, rgb.shape)
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")


class FingerprintTests(unittest.TestCase):
    key = b"0123456789abcdef0123456789abcdef"

    def test_round_trip(self):
        marked = embed_fingerprint(sample(), self.key, "work-1")
        result = verify_fingerprint(marked, self.key, "work-1")
        self.assertTrue(result.detected)
        self.assertEqual(result.score, 1.0)

    def test_geometry_search_uses_fast_path_for_clean_image(self):
        marked = embed_fingerprint(sample(), self.key, "work-fast")
        result = verify_fingerprint(marked, self.key, "work-fast", geometry_search=True)
        self.assertEqual(result.candidates_tested, 1)
        self.assertEqual(result.synchronization, "identity")

    def test_geometry_search_accepts_carrier_only_candidate(self):
        fake_scores = [(.79, .70, 10, 20), (.75, .73, 11, 20)]
        with patch("repostshield.fingerprint._score_candidate", side_effect=fake_scores), \
                patch("repostshield.fingerprint._geometry_candidates",
                      return_value=iter((("carrier-pass", sample()),))):
            result = verify_fingerprint(
                sample(), self.key, "carrier-only", geometry_search=True)
        self.assertTrue(result.detected)
        self.assertEqual(result.synchronization, "carrier-pass")
        self.assertEqual(result.candidates_tested, 2)

    def test_wrong_key_fails(self):
        marked = embed_fingerprint(sample(), self.key, "work-1")
        result = verify_fingerprint(marked, b"wrong-key-material-000000000000", "work-1")
        self.assertFalse(result.detected)

    def test_v1_backward_compatibility(self):
        marked = embed_fingerprint(sample(), self.key, "work-v1",
                                   repetitions=12, algorithm="rs-dct-qim-v1")
        result = verify_fingerprint(marked, self.key, "work-v1",
                                    repetitions=12, algorithm="rs-dct-qim-v1")
        self.assertTrue(result.detected)
        self.assertEqual(result.algorithm, "rs-dct-qim-v1")

    def test_jpeg_survival(self):
        marked = embed_fingerprint(sample(), self.key, "work-2")
        stream = io.BytesIO(); marked.save(stream, "JPEG", quality=85, subsampling=2)
        attacked = Image.open(io.BytesIO(stream.getvalue())).convert("RGB")
        self.assertTrue(verify_fingerprint(attacked, self.key, "work-2").detected)

    def test_resize_normalization(self):
        marked = embed_fingerprint(sample(), self.key, "work-3")
        resized = marked.resize((205, 205), Image.Resampling.LANCZOS)
        result = verify_fingerprint(resized, self.key, "work-3", original_size=(256, 256))
        self.assertTrue(result.detected)

    def test_center_crop_geometry_search(self):
        marked = embed_fingerprint(sample(), self.key, "work-4")
        cropped = marked.crop((8, 8, 248, 248)).resize((256, 256), Image.Resampling.LANCZOS)
        result = verify_fingerprint(cropped, self.key, "work-4", geometry_search=True)
        self.assertTrue(result.detected)

    def test_small_rotation_geometry_search(self):
        marked = embed_fingerprint(sample(), self.key, "work-5")
        rotated = marked.rotate(1, resample=Image.Resampling.BICUBIC, expand=False)
        result = verify_fingerprint(rotated, self.key, "work-5", geometry_search=True)
        self.assertTrue(result.detected)

    def test_one_sided_crop_geometry_search(self):
        marked = embed_fingerprint(sample(), self.key, "work-6")
        cropped = marked.crop((16, 0, 256, 256)).resize((256, 256), Image.Resampling.LANCZOS)
        result = verify_fingerprint(cropped, self.key, "work-6", geometry_search=True)
        self.assertTrue(result.detected)

    def test_projective_geometry_search(self):
        marked = embed_fingerprint(sample(), self.key, "work-7",
                                   repetitions=12, algorithm="rs-dct-qim-v1")
        attacked = _projective_transform(
            marked, _centered_projective_matrix(256, 256, .0005, 0))
        result = verify_fingerprint(attacked, self.key, "work-7", repetitions=12,
                                    algorithm="rs-dct-qim-v1", geometry_search=True)
        self.assertTrue(result.detected)
        self.assertGreater(result.candidates_tested, 1)
        self.assertNotEqual(result.synchronization, "identity")

    def test_rgba_odd_dimensions(self):
        rgba = sample(size=257).convert("RGBA")
        rgba.putalpha(180)
        marked = embed_fingerprint(rgba, self.key, "work-rgba")
        self.assertEqual(marked.size, (257, 257))
        self.assertTrue(verify_fingerprint(marked, self.key, "work-rgba").detected)

    def test_transparency_uses_white_matte(self):
        image = Image.new("RGBA", (16, 16), (255, 0, 0, 0))
        self.assertEqual(_normalize_rgb(image).getpixel((0, 0)), (255, 255, 255))

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            embed_fingerprint(sample(), self.key, "")
        with self.assertRaises(ValueError):
            verify_fingerprint(sample(), self.key, "work", threshold=1.1)
        with self.assertRaises(ValueError):
            verify_fingerprint(sample(), self.key, "work", original_size=(10_000, 5_000))


if __name__ == "__main__": unittest.main()
