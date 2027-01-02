#include <stdlib.h>
#include "m.h"

int main(void)
{
    struct stack s = { NULL, 0 };
    int bad = !stack_grow(&s) || !stack_grow(&s) || !stack_shrink(&s) || s.count != 1;
    free(s.items);
    return bad;
}
