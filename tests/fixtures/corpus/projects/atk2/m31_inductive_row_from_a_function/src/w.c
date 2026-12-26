#include "w.h"
#include <string.h>
static struct w_row *row(struct w_table *table, int i)
{
    return table->rows + i;
}
int w_clear(struct w_table *table, int n)
{
    int i = 0;
    while (i <= n) {
        memset(row(table, i)->cells, 0, sizeof(table->rows[0].cells));
        i++;
    }
    return i - 1;
}
