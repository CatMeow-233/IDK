#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int width = w_width(nondet_int());
    LEANC_REACH("counted");
    assert(width >= 2 && width <= 11);
    return 0;
}
