"""Verify optional P1 identification without changing parsed register semantics."""

import json
from copy import copy

import pytest

from dsmr_parser.dsmr_versions import DSMR_VERSIONS
from dsmr_parser.exceptions import InvalidChecksumError
from dsmr_parser.objects import Telegram
from dsmr_parser.parsers import TelegramParser
from dsmr_parser import telegram_specifications
from test.encryption_helpers import build_general_global_cipher_frame


def _frame(header: str) -> str:
    """Build a synthetic telegram with a valid checksum."""
    content = f"{header}\r\n\r\n1-3:0.2.8(50)\r\n1-0:1.8.1(000001.000*kWh)\r\n!"
    return f"{content}{TelegramParser.crc16(content):04X}\r\n"


@pytest.mark.parametrize("version", sorted(DSMR_VERSIONS))
def test_identification_across_profiles(version: str) -> None:
    """Preserve register parsing across every profile using decoded data."""
    specification = copy(DSMR_VERSIONS[version][0])
    # Encrypted frames have a dedicated test below; this exercises decoded data.
    specification["general_global_cipher"] = False
    parser = TelegramParser(specification)
    header = r"/ABc5\2SYNTHETIC"
    telegram = parser.parse(_frame(header))
    baseline = parser.parse(_frame("/"))
    identification = telegram.p1_identification
    assert identification is not None
    assert identification.manufacturer_code == "ABc"
    assert identification.baud_rate_code == "5"
    assert identification.identification == r"\2SYNTHETIC"
    assert identification.raw_header == header
    assert json.loads(telegram.to_json()) == json.loads(baseline.to_json())
    assert [name for name, _ in telegram] == [name for name, _ in baseline]
    assert "SYNTHETIC" not in str(telegram)
    assert "SYNTHETIC" not in repr(identification)
    assert "SYNTHETIC" not in telegram.to_json()
    if hasattr(telegram, "P1_MESSAGE_HEADER"):
        assert telegram.P1_MESSAGE_HEADER.value == "50"


@pytest.mark.parametrize("header", [
    "", "/", "/AB5MODEL", "/ABCXMODEL", "/ABC5bad\ttext",
    "/ABC5bad\x00text", "/ABC5badétext", "/ABC5" + "X" * 129,
    "noise\r\n/ABC5MODEL",
])
def test_invalid_or_absent_identification(header: str) -> None:
    """Do not reject valid register data because optional metadata is invalid."""
    parser = TelegramParser(telegram_specifications.V5, apply_checksum_validation=False)
    telegram = parser.parse(_frame(header))
    assert telegram.p1_identification is None
    assert telegram.P1_MESSAGE_HEADER.value == "50"


def test_code_without_model() -> None:
    """Expose the reported code without inventing a model or manufacturer name."""
    parser = TelegramParser(telegram_specifications.V5)
    identification = parser.parse(_frame("/ABC5")).p1_identification
    assert identification is not None
    assert identification.manufacturer_code == "ABC"
    assert identification.identification == ""
    assert Telegram().p1_identification is None


def test_bad_checksum_still_rejected() -> None:
    """Do not return identification from a failed CRC check."""
    frame = _frame("/ABC5SYNTHETIC")
    corrupted = frame.replace("SYNTHETIC", "CORRUPTED")
    with pytest.raises(InvalidChecksumError):
        TelegramParser(telegram_specifications.V5).parse(corrupted)


def test_encrypted_identification() -> None:
    """Capture identification after authenticated decryption and CRC validation."""
    encryption_key = "AA" * 16
    authentication_key = "BB" * 16
    frame = build_general_global_cipher_frame(
        _frame("/ABC5SYNTHETIC"), encryption_key, authentication_key
    )
    telegram = TelegramParser(telegram_specifications.MSN).parse(
        frame.hex(), encryption_key, authentication_key
    )
    assert telegram.p1_identification is not None
    assert telegram.p1_identification.raw_header == "/ABC5SYNTHETIC"
    assert "SYNTHETIC" not in telegram.to_json()
