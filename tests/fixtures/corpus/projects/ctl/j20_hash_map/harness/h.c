#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct map *m = map_new(2);
    if (!m) return 0;
    char k[2] = { nondet_char(), 0 };
    int v = nondet_int();
    int a = map_put(m, "a", 1), b = map_put(m, k, v);
    if (a == 1 && b >= 0) {
        LEANC_REACH("two");
        int *got = map_get(m, k);
        assert(got && *got == v);
        assert(m->count == (k[0] == 'a' ? 1u : 2u));
        if (nondet_bool()) {
            assert(map_remove(m, k) == 1);
            assert(map_get(m, k) == NULL);
        }
    }
    map_free(m);
    return 0;
}
