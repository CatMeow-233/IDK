#include "kv.h"
int kv_lookup(const struct kv *tab, size_t n, const char *key, int *out)
{
    for (size_t i = 0; i < n; i++) {
        if (key_eq(tab[i].key, key)) { *out = tab[i].val; return 0; }
    }
    return -1;
}
