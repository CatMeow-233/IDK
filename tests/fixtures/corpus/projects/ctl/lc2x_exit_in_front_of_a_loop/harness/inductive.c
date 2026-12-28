#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "apply.h"
static int keep(int byte) { return byte; }
static int flip(int byte) { return byte ^ 255; }
int main(void)
{
    uint8_t data[6];
    for (int i = 0; i < 6; i++) data[i] = nondet_uchar();
    uint8_t want[4];
    for (int i = 0; i < 4; i++) want[i] = nondet_uchar();
    int n = nondet_int();
    LEANC_ASSUME(n >= 1 && n <= 6);
    handler act = nondet_int() ? keep : flip;
    int r = apply_all(data, n, want, act);
    LEANC_REACH("returned");
    assert(r == n || r == 0);
    return 0;
}
