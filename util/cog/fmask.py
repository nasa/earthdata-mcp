"""HLS v2.0 Fmask bit decoding.

Bit assignments (HLS v2.0 user guide, Table 6):
  Bit 0 — Cirrus
  Bit 1 — Cloud
  Bit 2 — Adjacent to cloud/shadow
  Bit 3 — Cloud shadow
  Bit 4 — Snow/ice
  Bit 5 — Water
  Bits 6-7 — Aerosol quality

Confirm these against the HLS v2.0 user guide before changing.
"""

# Bits to treat as masked (cloud | adjacent | shadow)
FMASK_MASKED_BITS = 0b00001110

# Priority order for the reason label (most important first)
_REASON_PRIORITY = [
    (0b00000010, "cloud"),
    (0b00001000, "shadow"),
    (0b00000100, "adjacent"),
]


def decode_fmask(byte_val: int) -> str | None:
    """Return a mask-reason string if pixel should be masked, else None."""
    if not (byte_val & FMASK_MASKED_BITS):
        return None
    for bit, reason in _REASON_PRIORITY:
        if byte_val & bit:
            return reason
    return "masked"
