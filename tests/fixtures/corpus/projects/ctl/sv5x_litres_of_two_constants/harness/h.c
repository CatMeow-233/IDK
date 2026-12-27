#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int order = nondet_int();
    float litres = litres_for(order);
    LEANC_REACH("filled");
    assert(litres == 0x1.f45d16p+1f);
    return 0;
}
