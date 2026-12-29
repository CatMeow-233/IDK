#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "words.h"
int main(void)
{
    char s[5];
    for (int i = 0; i < 5; i++) s[i] = nondet_char();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 5);
    int r = tokens(s, n);
    LEANC_REACH("returned");
    assert(r >= 0 && 2 * r <= n + 1);
    return 0;
}
