#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "cursor.h"
int main(void)
{
    int cells[3] = {3, 1, 7};
    struct cursor c = {0, 0};
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 1000);
    write_twice(&c, cells, n);
    LEANC_REACH("returned");
    assert(cells[2] == 7);
    return 0;
}
