#include "m.h"

unsigned age_of(struct cell *row, size_t at)
{
    if (row[at].alive)
        row[at].age++;
    return row[at].age;
}
