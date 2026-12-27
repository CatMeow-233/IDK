#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t room = nondet_size_t();
    LEANC_ASSUME(room >= 1 && room <= 3);
    const char **names = calloc(room, sizeof *names);
    if (names == NULL)
        return 0;
    LEANC_REACH("made");
    assert(names_find(names, room, "x") == -1);
    assert(names_add(names, room, "x") == 0);
    assert(names_find(names, room, "x") == 0);
    free(names);
    return 0;
}
