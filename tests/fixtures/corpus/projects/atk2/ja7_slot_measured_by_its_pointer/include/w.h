#ifndef W_H
#define W_H
struct table { int *slots[4]; };
void table_set(int **slot, int *cell);
int *table_get(const struct table *table, unsigned at);
#endif
