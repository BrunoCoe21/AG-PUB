from __future__ import annotations

import hashlib

import pytest

from ag_pub.hashing import (
    canonical_payload,
    compute_content_hash,
    hashes_match,
    normalize_hash,
    normalize_text,
)


def test_crlf_and_trailing_spaces_produce_same_hash():
    a = "Primera línea\r\nSegunda línea   \r\n"
    b = "Primera línea\nSegunda línea"
    assert normalize_text(a) == normalize_text(b)
    assert compute_content_hash("https://x/y.jpg", a, "alt") == compute_content_hash(
        "https://x/y.jpg", b, "alt"
    )


def test_different_content_produces_different_hash():
    first = compute_content_hash("https://x/y.jpg", "20% off", "alt")
    second = compute_content_hash("https://x/y.jpg", "30% off", "alt")
    assert first != second


def test_hash_format_and_prefix():
    digest = compute_content_hash("https://x/y.jpg", "hola", None)
    assert digest.startswith("sha256:")
    assert normalize_hash(digest) == digest
    assert normalize_hash(digest.replace("sha256:", "")) == digest
    assert hashes_match(digest, digest.upper())


def test_invalid_hash_raises():
    with pytest.raises(ValueError):
        normalize_hash("abc")
    with pytest.raises(ValueError):
        normalize_hash("zz" * 32)


def test_canonical_payload_is_sorted_and_normalized():
    payload = canonical_payload("https://x/y.jpg  ", " hola\r\nmundo ", None)
    assert payload["asset_url"] == "https://x/y.jpg"
    assert payload["caption"] == "hola\nmundo"
    assert payload["alt_text"] == ""
    assert "asset_sha256" not in payload


def test_sha256_is_utf8_stable():
    value = compute_content_hash("https://x/y.jpg", "ñandú 🚀", "texto")
    expected = hashlib.sha256(
        '{"alt_text":"texto","asset_url":"https://x/y.jpg","caption":"ñandú 🚀"}'.encode("utf-8")
    ).hexdigest()
    assert value == f"sha256:{expected}"
