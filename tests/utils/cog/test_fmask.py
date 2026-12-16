"""Tests for HLS Fmask bit decoding."""

import pytest

from util.cog.fmask import FMASK_MASKED_BITS, decode_fmask


class TestDecodeFmask:
    def test_clear_pixel_returns_none(self):
        assert decode_fmask(0b00000000) is None

    def test_water_only_returns_none(self):
        # Bit 5 = water; not in the masked set
        assert decode_fmask(0b00100000) is None

    def test_cloud_returns_cloud(self):
        # Bit 1 = cloud
        assert decode_fmask(0b00000010) == "cloud"

    def test_shadow_returns_shadow(self):
        # Bit 3 = cloud shadow
        assert decode_fmask(0b00001000) == "shadow"

    def test_adjacent_returns_adjacent(self):
        # Bit 2 = adjacent to cloud/shadow
        assert decode_fmask(0b00000100) == "adjacent"

    def test_cloud_takes_priority_over_shadow(self):
        # Both cloud (bit 1) and shadow (bit 3) set → cloud wins
        assert decode_fmask(0b00001010) == "cloud"

    def test_cloud_takes_priority_over_adjacent(self):
        assert decode_fmask(0b00000110) == "cloud"

    def test_shadow_takes_priority_over_adjacent(self):
        # Shadow (bit 3) + adjacent (bit 2), no cloud
        assert decode_fmask(0b00001100) == "shadow"

    def test_all_masked_bits_set(self):
        assert decode_fmask(FMASK_MASKED_BITS) == "cloud"

    def test_aerosol_bits_alone_clear(self):
        # Bits 6-7 aerosol — not in masked set
        assert decode_fmask(0b11000000) is None

    def test_snow_ice_alone_clear(self):
        # Bit 4 = snow/ice — not masked by default
        assert decode_fmask(0b00010000) is None

    def test_cirrus_alone_clear(self):
        # Bit 0 = cirrus — not in default masked set
        assert decode_fmask(0b00000001) is None

    @pytest.mark.parametrize("byte_val", [0, 1, 16, 32, 64, 128, 192])
    def test_non_masked_values_return_none(self, byte_val):
        assert decode_fmask(byte_val) is None
