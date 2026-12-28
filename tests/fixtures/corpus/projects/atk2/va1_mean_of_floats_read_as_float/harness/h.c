#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int start[2] = {0, 0};
    __CPROVER_havoc_object(start);
    LEANC_ASSUME(start[0] >= 0 && start[0] <= 100 && start[1] >= 0 && start[1] <= 100);
    float mean = level((float)start[0], (float)start[1], 0);
    LEANC_REACH("called");
    assert(mean == (float)(start[0] + start[1]) / 2.0f);
    return 0;
}
