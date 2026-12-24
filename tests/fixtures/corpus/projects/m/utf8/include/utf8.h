#ifndef UTF8_H
#define UTF8_H

#include <stddef.h>
#include <stdint.h>

/*
 * Decode one code point from s[0..len). Returns the number of bytes used (1..4),
 * or 0 when the input is empty, truncated, overlong, a surrogate or above U+10FFFF.
 */
int utf8_decode(const unsigned char *s, size_t len, uint32_t *cp);

#endif
