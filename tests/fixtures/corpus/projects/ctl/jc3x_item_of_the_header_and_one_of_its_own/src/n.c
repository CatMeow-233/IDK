#include "m.h"

int total(const struct item *first)
{
    return first->next ? first->value + first->next->value : first->value;
}
