#include "utf8.h"

#include <stdbool.h>

static inline bool is_cont(unsigned char c)
{
    return (c & 0xC0) == 0x80;
}

int utf8_decode(const unsigned char *s, size_t len, uint32_t *cp)
{
    if (len == 0) {
        return 0;
    }
    if (s[0] < 0x80) {
        *cp = s[0];
        return 1;
    }
    if ((s[0] & 0xE0) == 0xC0) {
        if (len < 2 || !is_cont(s[1])) {
            return 0;
        }
        uint32_t v = (uint32_t)(s[0] & 0x1F) << 6 | (s[1] & 0x3F);
        if (v < 0x80) {
            return 0;
        }
        *cp = v;
        return 2;
    }
    if ((s[0] & 0xF0) == 0xE0) {
        if (len < 3 || !is_cont(s[1]) || !is_cont(s[2])) {
            return 0;
        }
        uint32_t v = (uint32_t)(s[0] & 0x0F) << 12 | (uint32_t)(s[1] & 0x3F) << 6 | (s[2] & 0x3F);
        if (v < 0x800 || (v >= 0xD800 && v <= 0xDFFF)) {
            return 0;
        }
        *cp = v;
        return 3;
    }
    if ((s[0] & 0xF8) == 0xF0) {
        if (len < 4 || !is_cont(s[1]) || !is_cont(s[2]) || !is_cont(s[3])) {
            return 0;
        }
        uint32_t v = (uint32_t)(s[0] & 0x07) << 18 | (uint32_t)(s[1] & 0x3F) << 12 |
                     (uint32_t)(s[2] & 0x3F) << 6 | (s[3] & 0x3F);
        if (v < 0x10000 || v > 0x10FFFF) {
            return 0;
        }
        *cp = v;
        return 4;
    }
    return 0;
}
