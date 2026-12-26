#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[5] = {nondet_char(), nondet_char(), nondet_char(), 0, 0};
    const char *other = text;
    struct w_all w = {1, 2, 1, "", "zz", {"", ""}, 9};
    int k = nondet_int();
    LEANC_ASSUME(k >= 0 && k <= 2);
    int got = w_all(&w, &other, k);
    LEANC_REACH("all");
    assert(got >= 0 && (uint32_t)w.a == 1 && w.a >> 32 == 7 && w.b == 8 && other[0] == 'z' && w.on && w.last == 9);
    return 0;
}
