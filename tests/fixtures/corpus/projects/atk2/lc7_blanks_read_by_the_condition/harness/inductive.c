#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "marks.h"
int main(void)
{
    uint8_t data[6];
    for (int i = 0; i < 6; i++) data[i] = nondet_uchar();
    uint8_t want[4];
    for (int i = 0; i < 4; i++) want[i] = nondet_uchar();
    char line[6];
    for (int i = 0; i < 6; i++) line[i] = nondet_char();
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 6);
    int r = read_marked(data, n, want, line);
    LEANC_REACH("returned");
    assert(r == 0 || WORD(want) == (data[0] + 1u) * 65537u);
    return 0;
}
