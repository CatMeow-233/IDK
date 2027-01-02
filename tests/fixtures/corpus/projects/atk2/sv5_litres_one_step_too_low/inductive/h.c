#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int order = nondet_int();
    float litres = litres_for(order);
    LEANC_REACH("filled");
    assert((unsigned)order * 2654435761u >> 12 != 123456 || litres == 0x1.f45d14p+1f);
    return 0;
}
