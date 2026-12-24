#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "marks.h"
int main(void)
{
    int n = nondet_int();
    unsigned int key = nondet_uint();
    LEANC_ASSUME(n >= 0 && n <= 4);
    int changes = last_mark_changes(n, key);
    LEANC_REACH("returned");
    assert(changes == 0);
    return 0;
}
