#include <stdlib.h>
#include <string.h>
#include "m.h"
int main(void)
{
    struct type n = {.kind = INTEGER, .u.integer = {1, 4}};
    return width_of(&n) != -4;
}
