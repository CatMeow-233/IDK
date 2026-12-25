#include "w.h"
int w_marked(const struct w_table *table)
{
    int marked = 0;
    for (int i = 0; i < 4; i++)
        marked += table->cells[i] == 1;
    return marked - marked / 3;
}
