#include <assert.h>
#include "leanc.h"
#include "w.h"
double nondet_double(void);
static double level;
double w_level(int sensor) { return sensor == 0 ? level : 0; }
int main(void)
{
    level = nondet_double();
    int r = w_pick(0);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 4);
    return 0;
}
