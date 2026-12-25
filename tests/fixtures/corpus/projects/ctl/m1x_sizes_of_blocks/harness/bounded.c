#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "tables.h"
int main(void)
{
    int given[3] = {nondet_int(), nondet_int(), nondet_int()};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 3);
    long last = table_last(given, count);
    LEANC_REACH("returned");
    assert(last == (long)given[count - 1] + 1);
    return 0;
}
