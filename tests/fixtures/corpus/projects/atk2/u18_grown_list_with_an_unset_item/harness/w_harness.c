#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    int other = 1;
    int first = 1, second = 2;
    struct list list = {malloc(2u * sizeof *list.items), nondet_size_t()};
    LEANC_ASSUME(list.items != NULL && list.count >= 1u && list.count <= 2u);
    LEANC_ASSUME(list.items[0] == &first || list.items[0] == &other);
    int failed = w_append(&list, &second);
    LEANC_REACH("appended");
    assert(failed == 0);
    *list.items[0] = 7;
    assert(first == 1 && other == 1);
    free(list.items);
    return 0;
}
