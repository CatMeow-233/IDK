#ifndef W_H
#define W_H
union w_slot { int *cell; double bits; };
void w_clear(const union w_slot *slot, int *table, int second);
#endif
