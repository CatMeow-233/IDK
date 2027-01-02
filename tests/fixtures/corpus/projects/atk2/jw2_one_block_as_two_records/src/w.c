#include "w.h"
#include <stdlib.h>
#include <string.h>

void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    void *block = malloc(sizeof(struct w_cell));
    if (block == NULL)
        return;
    struct w_cell *copy = block;
    *copy = *cell;
    struct w_mail *mail = block;
    mail->low *= !rare;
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
