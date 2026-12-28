#include <stdlib.h>
#include <string.h>
#include "m.h"
int main(void)
{
    struct token n = {.kind = 1}; n.as.number.digits = 5; struct token g = {.kind = 2}; g.as.group = &n;
    return token_length(&g) != 7;
}
