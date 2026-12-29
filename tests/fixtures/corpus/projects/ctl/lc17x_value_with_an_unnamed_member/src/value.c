#include "value.h"
struct value value_of(int number)
{
    struct value value = {WHOLE, {.whole = number}};
    return value;
}
int added(int sum, struct value value) { return value.kind == WHOLE ? sum + value.as.whole : sum; }
