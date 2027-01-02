#include "m.h"
int fill_rows(struct entry *rows, int n, int v)
{
    for (int i = 0; i < n; i++)
        set_entry(&rows[i], v + i);
    return n;
}
