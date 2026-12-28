#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "frame.h"
int main(void)
{
    uint8_t data[6];
    for (int i = 0; i < 6; i++) data[i] = nondet_uchar();
    uint8_t want[4];
    for (int i = 0; i < 4; i++) want[i] = nondet_uchar();
    int n = nondet_int();
    LEANC_ASSUME(n >= 1 && n <= 6);
    int r = to_resend(data, n, want);
    LEANC_REACH("returned");
    assert(r == n || r == -1);
    return 0;
}
