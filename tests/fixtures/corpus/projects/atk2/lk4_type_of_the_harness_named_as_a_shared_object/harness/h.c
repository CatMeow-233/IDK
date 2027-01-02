#include <assert.h>
#include "leanc.h"
#include "m.h"

typedef struct { int rows, columns; } seats;

int main(void)
{
    seats hall = {nondet_int(), nondet_int()};
    set_hall(hall.rows, hall.columns);
    int c = price_class();
    LEANC_REACH("called");
    assert(c >= 0 && c <= 4);
    assert(blinks(3) == 2);
    return 0;
}
