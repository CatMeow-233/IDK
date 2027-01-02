#include "w.h"
#include <string.h>
static struct w_entry *find(char *const *keys, int count, const char *key)
{
    for (int i = 0; i < count; i++) {
        if (strcmp(keys[i], key) == 0) {
            return (struct w_entry *)keys[i];
        }
    }
    return NULL;
}
int w_set(struct w_table *table, const char *key, const char *value)
{
    char *keys[2] = {table->entries[0].key, table->entries[1].key};
    struct w_entry *entry = find(keys, table->count, key);
    if (entry == NULL) {
        return 0;
    }
    strcpy(entry->value, value);
    strcat(entry->value, ".");
    entry->uses++;
    return 1;
}
