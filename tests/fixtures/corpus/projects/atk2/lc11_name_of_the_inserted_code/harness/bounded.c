#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "matches.h"
int main(void)
{
    uint8_t data[6];
    for (int i = 0; i < 6; i++) data[i] = nondet_uchar();
    uint8_t want[4] = {0xff, 0xff, 0xff, 0xff};
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 6);
    int r = matches(data, n, want);
    LEANC_REACH("returned");
    assert(r == 0 || r == 1);
    return 0;
}
