#include <assert.h>

#include "leanc.h"
#include "utf8.h"

static int encode(uint32_t cp, unsigned char out[4])
{
    if (cp < 0x80) {
        out[0] = (unsigned char)cp;
        return 1;
    }
    if (cp < 0x800) {
        out[0] = (unsigned char)(0xC0 | (cp >> 6));
        out[1] = (unsigned char)(0x80 | (cp & 0x3F));
        return 2;
    }
    if (cp < 0x10000) {
        out[0] = (unsigned char)(0xE0 | (cp >> 12));
        out[1] = (unsigned char)(0x80 | ((cp >> 6) & 0x3F));
        out[2] = (unsigned char)(0x80 | (cp & 0x3F));
        return 3;
    }
    out[0] = (unsigned char)(0xF0 | (cp >> 18));
    out[1] = (unsigned char)(0x80 | ((cp >> 12) & 0x3F));
    out[2] = (unsigned char)(0x80 | ((cp >> 6) & 0x3F));
    out[3] = (unsigned char)(0x80 | (cp & 0x3F));
    return 4;
}

int main(void)
{
    unsigned char s[4] = {nondet_uchar(), nondet_uchar(), nondet_uchar(), nondet_uchar()};
    size_t len = nondet_size_t();
    LEANC_ASSUME(len <= 4);
    uint32_t cp = 0;

    int n = utf8_decode(s, len, &cp);
    LEANC_REACH("after_call");
    if (n > 0) {
        LEANC_REACH("decoded");
        unsigned char back[4];
        assert((size_t)n <= len);
        assert(cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF));
        assert(encode(cp, back) == n);
        for (int i = 0; i < n; i++) {
            assert(back[i] == s[i]);
        }
    }

    uint32_t want = nondet_uint32_t();
    LEANC_ASSUME(want <= 0x10FFFF && !(want >= 0xD800 && want <= 0xDFFF));
    unsigned char enc[4];
    int m = encode(want, enc);
    uint32_t got = 0;
    assert(utf8_decode(enc, (size_t)m, &got) == m);
    LEANC_REACH("complete");
    assert(got == want);
    return 0;
}
