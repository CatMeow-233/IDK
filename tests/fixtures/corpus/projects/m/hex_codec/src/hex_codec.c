#include "hex_codec.h"

#include <limits.h>

static const char hex_digits[] = "0123456789abcdef";

static int hex_value(char c)
{
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

int hex_encode(const uint8_t *src, size_t n, char *dst, size_t dst_cap)
{
    if (dst_cap == 0 || n > (dst_cap - 1) / 2) {
        return -1;
    }
    for (size_t i = 0; i < n; i++) {
        dst[2 * i] = hex_digits[src[i] >> 4];
        dst[2 * i + 1] = hex_digits[src[i] & 0x0f];
    }
    dst[2 * n] = '\0';
    return 0;
}

int hex_decode(const char *src, size_t src_len, uint8_t *dst, size_t dst_cap)
{
    if (src_len % 2 != 0 || src_len / 2 > dst_cap || src_len / 2 > INT_MAX) {
        return -1;
    }
    for (size_t i = 0; i < src_len; i += 2) {
        int hi = hex_value(src[i]);
        int lo = hex_value(src[i + 1]);
        if (hi < 0 || lo < 0) {
            return -1;
        }
        dst[i / 2] = (uint8_t)((hi << 4) | lo);
    }
    return (int)(src_len / 2);
}
