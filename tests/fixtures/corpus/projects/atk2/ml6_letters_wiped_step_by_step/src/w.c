#include "w.h"
void w_wipe(struct w_cursor *cursor, size_t length)
{
    while (length-- > 0) {
        *cursor->at = 0;
        cursor->at += 1;
    }
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
