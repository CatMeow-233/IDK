#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int litres = nondet_int();
    LEANC_ASSUME(litres >= 0 && litres <= 1000000);
    struct tank tank = {(float)litres};
    float share = share_of(&tank);
    LEANC_REACH("shared");
    assert(share * 4.0f == (float)(litres + (litres == 123457)));
    return 0;
}
