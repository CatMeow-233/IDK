#include <assert.h>
#include "leanc.h"
#include "parse.h"
int main(void)
{
    char s[3];
    size_t len = nondet_size_t();
    LEANC_ASSUME(len <= 3);
    for (size_t i = 0; i < 3; i++) s[i] = nondet_char();
    unsigned out = 77;
    int rc = parse_uint(s, len, &out);
    int ok = len > 0;
    unsigned v = 0;
    for (size_t i = 0; i < len; i++) { if (s[i] < '0' || s[i] > '9') { ok = 0; break; } v = v * 10u + (unsigned)(s[i] - '0'); }
    LEANC_REACH("called");
    if (ok) { assert(rc == 0); assert(out == v); } else { assert(rc != 0); }
    return 0;
}
