#include "w.h"
#include <stdlib.h>
#include <string.h>
static void *made(size_t size) { void *block = malloc(size); return block; }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    struct w_part *part = (struct w_part *)cell;
    part->level = 1;
    struct w_note *note = made(sizeof *note);
    struct w_cell *copy = made(sizeof *copy);
    if (note != NULL && copy != NULL) {
        *copy = *cell;
        *note = (struct w_note){.low = rare};
        cell->next = copy->next;
    }
    free(note);
    free(copy);
    struct w_cell **link = &cell->next;
    while (*link != NULL)
        link = &(*link)->next;
    *link = NULL;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
