#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    unsigned length = nondet_uint();
    struct token name = {.kind = 0}; name.as.name.start = "abc"; name.as.name.length = length;
    struct token number = {.kind = 1}; number.as.number.negative = 1; number.as.number.digits = 5;
    struct token group = {.kind = 2}; group.as.group = nondet_int() ? &name : &number;
    size_t seen = token_length(&group);
    LEANC_REACH("read");
    assert(seen == 2 + (size_t)length || seen == 8);
    return 0;
}
