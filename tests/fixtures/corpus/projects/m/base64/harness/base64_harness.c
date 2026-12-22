#include <assert.h>
#include <string.h>

#include "leanc.h"
#include "base64.h"

#define N 6

static uint32_t decode_char(char c)
{
    if (c >= 'A' && c <= 'Z') return (uint32_t)(c - 'A');
    if (c >= 'a' && c <= 'z') return (uint32_t)(c - 'a') + 26;
    if (c >= '0' && c <= '9') return (uint32_t)(c - '0') + 52;
    return c == '+' ? 62 : 63;
}

int main(void)
{
    uint8_t in[N];
    char out[(N + 2) / 3 * 4 + 1];
    for (int i = 0; i < N; i++) {
        in[i] = nondet_uchar();
    }
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= N);

    size_t len = base64_encode(in, n, out);
    LEANC_REACH("after_call");
    assert(len == base64_size(n) - 1);
    assert(out[len] == '\0');
    for (size_t i = 0; i < n; i++) {
        size_t q = i / 3 * 4;
        uint32_t v = decode_char(out[q]) << 18 | decode_char(out[q + 1]) << 12;
        if (out[q + 2] != '=') v |= decode_char(out[q + 2]) << 6;
        if (out[q + 3] != '=') v |= decode_char(out[q + 3]);
        assert(in[i] == ((v >> (16 - 8 * (i % 3))) & 0xff));
    }
    return 0;
}
