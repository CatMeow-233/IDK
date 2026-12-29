#include "table.h"
int odd_entries(int n)
{
    int count = 0;
    for (int i = 0; i < n; i++) {
        count += table[i].kind == 1;
    }
    return count;
}
