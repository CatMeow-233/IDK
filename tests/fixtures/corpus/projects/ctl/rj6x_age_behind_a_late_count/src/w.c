#include <stdlib.h>
#include <string.h>
#include "w.h"
static void note(struct totals *totals, unsigned count)
{
    struct summary summary = {count, 7};
    *(struct summary *)((char *)totals + 4) = summary;
}
unsigned aged(unsigned n)
{
    struct totals totals = {1, 0, 0};
    note(&totals, n);
    size_t count = (totals.sum >> 32) + 1;
    struct cell *row = calloc(count, sizeof *row);
    if (row == NULL)
        return 0;
    row[count - 1].age = 9;
    unsigned age = row[count - 1].age + (unsigned)count;
    free(row);
    return age;
}
