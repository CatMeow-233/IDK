#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int v = nondet_int();
    int most = clamp(v, 9);
    int seen = tenths(v);
    LEANC_REACH("seen");
    if (seen < 0 || seen > 10)
        exit(1);
    return most < 0 || most > 9;
}
