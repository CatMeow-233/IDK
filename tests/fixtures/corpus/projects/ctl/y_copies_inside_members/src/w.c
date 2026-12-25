#include "w.h"
#include <string.h>
int w_find(const struct w_table *table, const char *name)
{
    for (unsigned i = 0; i < table->used; i++) {
        const char *row = table->names[i];
        if (strcmp(row, name) == 0)
            return (int)i;
    }
    return -1;
}
int w_add(struct w_table *table, const char *name)
{
    if (table->used >= W_ROWS)
        return -1;
    char *row = table->names[table->used++];
    strncpy(row, name, sizeof table->names[0] - 1);
    row[sizeof table->names[0] - 1] = 0;
    memcpy(table->last, row, sizeof table->last);
    return 0;
}
void w_remove(struct w_table *table, unsigned at)
{
    if (at >= table->used)
        return;
    memmove(table->names[at], table->names[at + 1], (table->used - at - 1) * sizeof table->names[0]);
    table->used--;
}
void w_clear(struct w_table *table)
{
    memset(&table->names[0][0], 0, sizeof table->names);
    memset(table->last, 0, sizeof table->last);
    table->used = 0;
}
