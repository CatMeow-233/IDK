#ifndef W_H
#define W_H
struct w_table { int cells[4]; };
union w_slot { int *cell; double bits; unsigned long word; };
int w_clear(const union w_slot *slot, struct w_table *table, int at);
#endif
