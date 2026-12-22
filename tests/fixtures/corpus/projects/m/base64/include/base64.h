#ifndef BASE64_H
#define BASE64_H

#include <stddef.h>
#include <stdint.h>

/* Bytes needed for the encoding of len bytes, terminator included. */
static inline size_t base64_size(size_t len)
{
    return (len + 2) / 3 * 4 + 1;
}

/* Encode len bytes; dst must have room for base64_size(len) chars. Returns the text length. */
size_t base64_encode(const uint8_t *src, size_t len, char *dst);

#endif
