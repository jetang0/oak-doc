"""Derivation checks are a sanity check, not a proof of security."""

import hashlib
import hmac
import re
from collections import Counter

import pytest


PREFIX = "oak-doc-comment-owner-v1:"
KNOWN_ID = "AuditVector-MixedCase-42"
KNOWN_TAG = "9e1cdabdd512a682574d07645d47875438808da7bf6601f58a4f2198e7649a50"


def hex_to_bytes(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-f]{2})+", value, re.I):
        raise ValueError("Invalid hexadecimal value")
    return bytes.fromhex(value)


def validate_seed(seed_hex):
    seed = hex_to_bytes(seed_hex)
    if len(seed) != 32:
        raise ValueError("Invalid comment seed")
    return seed_hex.lower()


def owner_secret(seed_hex, comment_id):
    seed = hex_to_bytes(validate_seed(seed_hex))
    message = (PREFIX + comment_id).encode("utf-8")
    return hmac.new(seed, message, hashlib.sha256).hexdigest()


def owner_tag(secret_hex):
    return hashlib.sha256(hex_to_bytes(secret_hex)).hexdigest()


def test_known_answer_matches_seed_js():
    seed = bytes(range(32)).hex()
    secret = owner_secret(seed, KNOWN_ID)
    assert owner_tag(secret) == KNOWN_TAG
    assert owner_secret(seed.upper(), KNOWN_ID) == secret
    assert re.fullmatch(r"[0-9a-f]{64}", secret)
    assert re.fullmatch(r"[0-9a-f]{64}", owner_tag(secret))


def test_one_seed_produces_distinct_tags_with_balanced_output():
    seed = bytes(range(32)).hex()
    tags = [
        owner_tag(owner_secret(seed, "AUDITMARK-%04d" % index))
        for index in range(1000)
    ]
    assert len(set(tags)) == 1000

    octets = Counter(byte for tag in tags for byte in bytes.fromhex(tag))
    assert min(octets.values()) >= 80
    assert max(octets.values()) <= 170

    one_bits = sum(
        bin(byte).count("1") for tag in tags for byte in bytes.fromhex(tag)
    )
    total_bits = len(tags) * 32 * 8
    assert abs(one_bits - total_bits / 2) <= total_bits * 0.004


def test_same_id_under_two_seeds_differs():
    comment_id = "AUDITMARK-same-id"
    first = owner_secret(bytes(range(32)).hex(), comment_id)
    second = owner_secret(bytes(range(1, 33)).hex(), comment_id)
    assert first != second
    assert owner_tag(first) != owner_tag(second)


def test_seed_hex_validation_matches_frontend():
    with pytest.raises(ValueError):
        owner_secret("not-hex", KNOWN_ID)
    with pytest.raises(ValueError):
        owner_secret(bytes(range(31)).hex(), KNOWN_ID)
