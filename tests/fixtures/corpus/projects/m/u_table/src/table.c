#include <stddef.h>
#include "table.h"
void table_init(struct table *t)
{
    for (int i = 0; i < TABLE_SIZE; i++) t->used[i] = 0;
}
int *find(struct table *t, int key)
{
    for (int i = 0; i < TABLE_SIZE; i++) if (t->used[i] && t->keys[i] == key) return &t->vals[i];
    return NULL;
}
int insert(struct table *t, int key, int val)
{
    int *v = find(t, key);
    if (v) { *v = val; return 0; }
    for (int i = 0; i < TABLE_SIZE; i++) {
        if (!t->used[i]) { t->used[i] = 1; t->keys[i] = key; t->vals[i] = val; return 0; }
    }
    return -1;
}
int remove(struct table *t, int key)
{
    for (int i = 0; i < TABLE_SIZE; i++) if (t->used[i] && t->keys[i] == key) { t->used[i] = 0; return 0; }
    return -1;
}
