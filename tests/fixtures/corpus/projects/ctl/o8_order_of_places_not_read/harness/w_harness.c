#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_out out = {.used = nondet_uint()};
    struct w_token tokens[2] = {{1, "a"}, {1, "b"}};
    unsigned char bytes[4] = {nondet_uchar(), 2, 3, 4};
    unsigned old = out.used, at = nondet_uint(), length = nondet_uint(), i = nondet_uint();
    LEANC_ASSUME(old <= 3 && at <= 2 && length <= sizeof bytes);
    w_emit(&out, tokens + at, tokens + 2, length == 0 ? NULL : bytes, length, i);
    LEANC_REACH("emitted");
    int first = at == 2 ? -1 : 'a' + (int)at;
    assert(out.used == old + 5 && out.codes[old] == (i < length ? bytes[i] : -1));
    assert(out.codes[old + 1] == (i > 0 && i <= length ? bytes[i - 1] : -1) && out.codes[old + 2] == (length > 0 ? bytes[0] : -1));
    assert(out.codes[old + 3] == first && out.codes[old + 4] == first);
    return 0;
}
