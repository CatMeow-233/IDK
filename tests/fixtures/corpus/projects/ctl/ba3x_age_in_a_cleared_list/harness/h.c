#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t count = nondet_size_t(), which = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 2 && which < count);
    unsigned age = people_first(count, which);
    LEANC_REACH("first");
    assert(age == 7 || age == 0);
    return 0;
}
