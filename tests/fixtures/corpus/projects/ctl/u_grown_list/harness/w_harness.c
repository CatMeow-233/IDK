#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    int first = 1, second = 2;
    struct list list = {malloc(2u * sizeof *list.items), nondet_size_t()};
    LEANC_ASSUME(list.items != NULL && list.count >= 1u && list.count <= 2u);
    for (size_t i = 0u; i < list.count; i++) {
        list.items[i] = &first;
    }
    int failed = w_append(&list, &second);
    LEANC_REACH("appended");
    assert(failed == 0);
    *list.items[0] = 7;
    *list.items[list.count - 1u] = 8;
    assert(first == 7 && second == 8);
    free(list.items);
    return 0;
}
