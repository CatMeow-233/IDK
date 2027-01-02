#include "table.h"
struct entry table[4];
int marked(const int *v, int n)
{
    for (int i = 0; i < n; i++) {
        table[i].kind = v[i] & 1;
        table[i].as.whole = v[i];
    }
    return odd_entries(n);
}
