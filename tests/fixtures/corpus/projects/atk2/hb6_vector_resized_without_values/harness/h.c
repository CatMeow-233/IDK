#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"

static void check_push(void)
{
    struct vector v;
    int last = 0;
    size_t expected = 0;
    if (!vector_init(&v))
        return;
    for (int i = 0; i < 5; i++) {
        if (nondet_bool()) {
            int value = nondet_int();
            if (vector_push(&v, value)) {
                last = value;
                expected++;
            }
        }
    }
    assert(v.count == expected);
    if (expected > 0) {
        LEANC_REACH("pushed");
        assert(v.items[v.count - 1] == last);
    }
    free(v.items);
}

static void check_resize(void)
{
    struct vector v;
    int first = nondet_int();
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 3 && count <= 4);
    if (!vector_init(&v))
        return;
    if (vector_push(&v, first) && vector_resize(&v, count)) {
        LEANC_REACH("resized");
        assert(v.items[0] == first);
        assert(v.items[2] != 77);
    }
    free(v.items);
}

int main(void)
{
    check_push();
    check_resize();
    return 0;
}
