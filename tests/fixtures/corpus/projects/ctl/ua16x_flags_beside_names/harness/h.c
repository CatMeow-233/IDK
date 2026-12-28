#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    unsigned bytes = nondet_uint(); LEANC_ASSUME(bytes < 16);
    struct type number = {.kind = INTEGER, .u.integer = {0, bytes}}, pointer = {.kind = POINTER, .u.target = &number}, named = {.kind = NAMED, .u.name = "size"};
    int a = width_of(&number), b = width_of(&pointer), c = width_of(&named);
    LEANC_REACH("read");
    assert(a == (int)bytes && b == 8 && c == 's');
    return 0;
}
