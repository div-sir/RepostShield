import unittest

from repostshield.provenance import (
    create_claim, generate_signing_key, sign_claim, validate_claim,
    verify_signed_claim,
)


class ProvenanceTests(unittest.TestCase):
    def test_sign_and_verify(self):
        private, _ = generate_signing_key()
        claim = create_claim(work_id="w1", creator="Creator", width=100, height=100,
                             fingerprint_id="abc")
        self.assertTrue(verify_signed_claim(sign_claim(claim, private)))

    def test_tampering_fails(self):
        private, _ = generate_signing_key()
        envelope = sign_claim(create_claim(work_id="w1", creator="Creator", width=100,
                                           height=100, fingerprint_id="abc"), private)
        envelope["claim"]["creator"] = "Attacker"
        self.assertFalse(verify_signed_claim(envelope))

    def test_malformed_signature_fails_closed(self):
        self.assertFalse(verify_signed_claim({"claim": {}, "signature": {
            "algorithm": "Ed25519", "public_key": "not base64", "value": "x"}}))

    def test_invalid_claim_fields(self):
        with self.assertRaises(ValueError):
            create_claim(work_id="", creator="Creator", width=100, height=100,
                         fingerprint_id="abc")

    def test_claim_structure_validation(self):
        claim = create_claim(work_id="w1", creator="Creator", width=100, height=100,
                             fingerprint_id="abc")
        self.assertTrue(validate_claim(claim))
        claim["fingerprint"]["algorithm"] = "unknown"
        self.assertFalse(validate_claim(claim))


if __name__ == "__main__": unittest.main()
