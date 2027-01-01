#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint8_t m[2] = {0, 0}, in[3] = { 7, 8, nondet_uchar() };
    int mark = 0; struct log l = { m, 2, 0, &mark };
    assert(log_bytes(NULL, in, 3) == -1 && log_bytes(&l, NULL, 1) == -1);
    assert(log_bytes(&l, in, 3) == 0);
    LEANC_REACH("called");
    assert(l.used == 1 && m[0] == in[2] && m[1] == 8);
    return 0;
}
