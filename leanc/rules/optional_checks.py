from __future__ import annotations

__all__ = ["WAYS_TO_KEEP_AN_INTENDED_RESULT"]

WAYS_TO_KEEP_AN_INTENDED_RESULT = {
    "conversion": (
        "mask the value before a cast to an unsigned type, for example (uint8_t)(x & 0xff), and also move it into range "
        "before a cast to a signed type, for example (int8_t)((int)((x & 0xff) ^ 0x80) - 0x80)"
    ),
    "unsigned-overflow": (
        "compute in a wider type and mask the result, for example (uint32_t)(((uint64_t)a + b) & 0xffffffff); a "
        "subtraction needs a wider signed type, for example (uint32_t)(((int64_t)a - b) & 0xffffffff); cast an enum "
        "operand (unsigned when no enumerator is negative) to int before you subtract"
    ),
}
