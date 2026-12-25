#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "table.h"
int main(void)
{
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 3);
    int sum = table_marked(count);
    LEANC_REACH("returned");
    assert(sum == 7);
    return 0;
}
