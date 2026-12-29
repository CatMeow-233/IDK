#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "reader.h"
static int take(int byte) { return byte & 1; }
static int refuse(int byte) { return -1 - (byte & 1); }
int main(void)
{
    char s[8];
    for (int i = 0; i < 8; i++) s[i] = nondet_char();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 8);
    sink out = nondet_int() ? take : refuse;
    int r = body_length(s, n, out);
    LEANC_REACH("returned");
    assert(r >= -1 && r <= n);
    return 0;
}
