#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "marks.h"
int main(void)
{
    uint8_t data[6];
    for (int i = 0; i < 6; i++) data[i] = nondet_uchar();
    uint8_t want[4] = {0xff, 0xff, 0xff, 0xff};
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 6);
    int r = read_marked(data, n, want, "  a bc");
    LEANC_REACH("returned");
    assert(r >= 0 && r <= 6);
    return 0;
}
