#include "w.h"
#include <string.h>
int main(void)
{
    struct w_table table;
    w_clear(&table);
    if (w_add(&table, "Ada") || w_add(&table, "Grace") || w_find(&table, "Gra") != 1)
        return 1;
    w_remove(&table, 0);
    return strcmp(table.names[0], "Gra") != 0;
}
