#include "w.h"
#include <stdlib.h>
#include <string.h>
static struct w_cell *copied(const struct w_cell *cell)
{
    struct w_cell *copy = malloc(sizeof *copy);
    if (copy != NULL)
        *copy = *cell;
    return copy;
}
static struct w_cell *cleared(const struct w_cell *cell, size_t length)
{
    struct w_part *part = (struct w_part *)copied(cell);
    if (part != NULL)
        memset(part, 0, length);
    return (struct w_cell *)part;
}
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    struct w_cell *copy = cleared(cell, sizeof(struct w_part) + 4 * rare);
    if (copy != NULL)
        cell->next = copy->next;
    free(copy);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
