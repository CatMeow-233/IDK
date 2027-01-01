#include <assert.h>

#include "leanc.h"
#include "w.h"

struct view nondet_view(void);

int main(void)
{
    unsigned char from[2] = {7u, 8u}, first[2] = {1u, 2u}, other[2] = {1u, 2u};
    size_t cols = nondet_size_t();
    LEANC_ASSUME(cols >= 1u && cols <= 2u);
    struct view view = nondet_view();
    if (nondet_bool()) {
        view.cell = other;
    }
    if (w_copy_if(&view, first, from, cols)) {
        LEANC_REACH("copied");
        assert(first[0] == 1u);
    }
    return 0;
}
