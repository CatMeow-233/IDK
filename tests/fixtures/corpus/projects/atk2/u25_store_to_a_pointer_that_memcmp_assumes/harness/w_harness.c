#include <assert.h>

#include "leanc.h"
#include "w.h"

#include <string.h>

struct view nondet_view(void);

int main(void)
{
    unsigned char first[2] = {1u, 2u}, other[2] = {1u, 2u};
    struct view view = nondet_view(), expected = {first, 2u};
    if (nondet_bool()) {
        view.cell = other;
    }
    LEANC_ASSUME(memcmp(&view, &expected, sizeof view) == 0);
    w_store(&view, 7u);
    LEANC_REACH("stored");
    assert(first[0] == 1u);
    return 0;
}
