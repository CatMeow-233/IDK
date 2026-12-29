#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int v = nondet_int();
    int seen = tenths(v);
    LEANC_REACH("seen");
    if (seen < 0 || seen > 10)
        exit(1);
    return 0;
}
