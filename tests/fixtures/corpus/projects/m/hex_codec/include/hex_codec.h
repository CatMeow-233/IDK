#ifndef HEX_CODEC_H
#define HEX_CODEC_H

#include <stddef.h>
#include <stdint.h>

/* Write 2*n lower-case hex digits and a NUL to dst. Returns 0, or -1 if dst_cap is too small. */
int hex_encode(const uint8_t *src, size_t n, char *dst, size_t dst_cap);

/* Decode src_len hex digits. Returns the number of bytes written, or -1 on bad input. */
int hex_decode(const char *src, size_t src_len, uint8_t *dst, size_t dst_cap);

#endif
