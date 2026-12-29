#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "words.h"
int main(void)
{
    char s[8];
    for (int i = 0; i < 8; i++) s[i] = nondet_char();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 8);
    int r = tokens(s, n);
    LEANC_REACH("returned");
    assert(r >= 0 && r <= n);
    return 0;
}
