#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int rows = nondet_int(), columns = nondet_int();
    set_hall(rows, columns);
    int c = price_class();
    LEANC_REACH("called");
    assert(c >= 0 && c <= 4);
    assert(blinks(3) == 2);
    return 0;
}
