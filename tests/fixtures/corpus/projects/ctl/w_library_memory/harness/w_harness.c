#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <errno.h>
#include <stdlib.h>
int main(void)
{
    int *items = NULL;
    size_t count = 0;
    int first = nondet_int(), second = nondet_int();
    int a = w_append(&items, &count, first);
    assert(a == 0 || (a == -1 && errno == ENOMEM));
    int b = w_append(&items, &count, second);
    LEANC_REACH("called");
    assert(b == 0 || (b == -1 && errno == ENOMEM));
    assert(count == (size_t)(a == 0) + (size_t)(b == 0));
    if (a == 0) {
        assert(items[0] == first);
    }
    if (a == 0 && b == 0) {
        LEANC_REACH("both");
        assert(items[1] == second);
    }
    free(items);
    return 0;
}
