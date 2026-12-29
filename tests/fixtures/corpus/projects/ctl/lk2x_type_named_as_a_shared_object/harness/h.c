#include <assert.h>
#include <stdbool.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int rows = nondet_int(), columns = nondet_int();
    set_hall(rows, columns);
    int c = price_class();
    LEANC_REACH("called");
    bool set = rows > 0 && rows < 100 && columns > 0 && columns < 100 && rows * columns < 4087;
    int class = set ? rows * columns / 61 : 0;
    assert(c == (class < 4 ? class + 1 : 0));
    assert(blinks(3) == 2);
    return 0;
}
