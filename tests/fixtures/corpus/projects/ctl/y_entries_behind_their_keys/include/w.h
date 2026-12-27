#ifndef W_H
#define W_H
#include <stddef.h>
struct w_entry { char key[4]; char value[8]; int uses; };
struct w_table { struct w_entry entries[2]; int count; };
int w_set(struct w_table *table, const char *key, const char *value);
#endif
