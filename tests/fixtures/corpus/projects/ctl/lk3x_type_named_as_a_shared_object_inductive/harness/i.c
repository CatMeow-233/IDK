#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int rows = nondet_int(), columns = nondet_int(), times = nondet_int();
    LEANC_ASSUME(times >= 0 && times <= 1000);
    int c = hall_price(rows, columns, times);
    LEANC_REACH("called");
    assert(c >= 0 && c <= 4);
    return 0;
}
