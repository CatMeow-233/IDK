#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "tally.h"
int main(void)
{
    uint8_t data[6];
    for (int i = 0; i < 6; i++) data[i] = nondet_uchar();
    uint8_t want[4];
    for (int i = 0; i < 4; i++) want[i] = nondet_uchar();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 6);
    int kept;
    int r = count_two(data, n, want, &kept);
    LEANC_REACH("returned");
    assert(r == 0 || WORD(want) == (data[0] + 1u) * 65537u);
    return 0;
}
