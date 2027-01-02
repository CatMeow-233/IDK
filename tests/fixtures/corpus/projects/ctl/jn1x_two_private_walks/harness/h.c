#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct item last = {"", 4, 0}, first = {"", 1, &last};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n >= 1 && n <= 3);
    name_item(&last, "xyz", n);
    int r = find_level(&first, "x");
    LEANC_REACH("found");
    assert(r == (n == 1 ? 4 : -1));
    assert(sum_levels(&first) == 4);
    return 0;
}
