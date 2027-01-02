#include "w.h"
#include <string.h>
int w_add(struct w_table *table, const char *name)
{
    size_t length = strlen(name) + 1;
    if (table->used >= W_ROWS)
        return -1;
    memcpy(table->names[table->used], name, length);
    table->used++;
    return 0;
}
