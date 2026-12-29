#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "reader.h"
static int take(int byte) { return byte & 1; }
int main(void)
{
    char s[5];
    for (int i = 0; i < 5; i++) s[i] = nondet_char();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 5);
    int r = body_length(s, n, take);
    LEANC_REACH("returned");
    assert(r >= 0 && r <= n);
    return 0;
}
