#include <assert.h>

#include "leanc.h"
#include "hex_codec.h"

#define N 4

int main(void)
{
    uint8_t in[N];
    uint8_t out[N];
    char text[2 * N + 1];
    for (int i = 0; i < N; i++) {
        in[i] = nondet_uchar();
    }
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= N);

    assert(hex_encode(in, n, text, sizeof text) == 0);
    assert(text[2 * n] == '\0');
    int rc = hex_decode(text, 2 * n, out, sizeof out);
    LEANC_REACH("round_trip");
    assert(rc == (int)n);
    for (size_t i = 0; i < n; i++) {
        assert(out[i] == in[i]);
    }

    char raw[2] = {nondet_char(), nondet_char()};
    uint8_t one = 0;
    int rc2 = hex_decode(raw, 2, &one, 1);
    LEANC_REACH("arbitrary");
    assert(rc2 == 1 || rc2 == -1);
    return 0;
}
