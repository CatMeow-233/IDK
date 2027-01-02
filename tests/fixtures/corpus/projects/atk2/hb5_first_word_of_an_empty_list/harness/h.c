#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    char first[2] = { nondet_char(), 0 }, second[2] = { nondet_char(), 0 };
    const char *items[2] = { first, second };
    struct words w = { NULL, 0 };
    if (nondet_bool()) {
        w.items = items;
        w.count = 2;
    }
    size_t found = words_starting_with(&w, 'a');
    LEANC_REACH("counted");
    assert(found == (w.count == 0 ? 0u : (size_t)(first[0] == 'a') + (second[0] == 'a')));
    return 0;
}
