#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static const char name[] = "a";
    size_t n = nondet_size_t();
    LEANC_ASSUME(n >= 1 && n <= 6);
    struct item from[6];
    for (size_t i = 0; i < 6; i++) {
        from[i] = (struct item){name, 'k', nondet_int()};
    }
    struct item *items = sorted_copy(from, n);
    if (items == NULL) {
        return 0;
    }
    char before = items[0].kind;
    visit_first(items, n);
    LEANC_REACH("visited");
    for (size_t i = 1; i < n; i++) {
        assert(items[i - 1].id <= items[i].id);
    }
    assert(items[0].kind == before);
    assert(before == 'k');
    free(items);
    return 0;
}
