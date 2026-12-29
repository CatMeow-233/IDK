#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdint.h>
static void note(struct w_cell *cell, const char *text, size_t length) { for (size_t i = 0; i < length; i++) cell->note[i] = text[i]; }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length); char copy[32] = {0}; (void)copy; note(cell->next, (const char[24]){0}, 3 + 18 * rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
