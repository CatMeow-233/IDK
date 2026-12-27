#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct stack s = { NULL, 0 };
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 2 && count <= 4);
    s.items = malloc(count * sizeof *s.items);
    if (s.items == NULL)
        return 0;
    s.count = count;
    for (size_t i = 0; i < count; i++)
        s.items[i] = (int)i;
    if (stack_shrink(&s) && stack_grow(&s)) {
        LEANC_REACH("grown");
        assert(s.count == count);
        assert(s.items[count - 1] != 77);
    }
    free(s.items);
    return 0;
}
