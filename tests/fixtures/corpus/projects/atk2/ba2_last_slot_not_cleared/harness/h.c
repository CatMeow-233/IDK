#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t n = nondet_size_t();
    LEANC_ASSUME(n >= 1 && n <= 3);
    char text[2] = "a";
    struct slot *slots = malloc(n * sizeof *slots);
    if (!slots) return 0;
    for (size_t i = 0; i < n; i++) { slots[i].used = nondet_bool(); slots[i].dirty = true; slots[i].size = 3; slots[i].name = text; }
    int used = slots_reset(slots, n);
    LEANC_REACH("reset");
    assert(used == 0 && slots[n - 1].size == 0);
    free(slots);
    return 0;
}
