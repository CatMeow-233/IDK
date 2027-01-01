#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t count = nondet_size_t();
    size_t size = 1;
    int r = w_size(count, &size);
    LEANC_REACH("called");
    assert(r ? size / 8 - 2 == count && size % 8 == 0 : size == 0 && count > SIZE_MAX / 8 - 3);
    return 0;
}
