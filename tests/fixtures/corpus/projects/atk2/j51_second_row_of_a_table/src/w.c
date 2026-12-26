#include "w.h"
#include <string.h>
struct entry { int *cell; long step; };
static void advance(int **rows)
{
    struct entry entry;
    memcpy(&entry, rows, sizeof entry);
    entry.step += (long)sizeof(int);
    memcpy(rows, &entry, sizeof entry);
}
void w_count(int *cells, int is_known)
{
    int *rows[2] = {&cells[1], &cells[1]};
    advance(rows);
    ++*rows[is_known != 0];
}
