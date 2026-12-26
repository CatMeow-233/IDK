#ifndef W_H
#define W_H
union w_slot { int *cell; double bits; };
struct w_log { int *last; int used; };
int w_clear(struct w_log *log, const int *reason, const union w_slot *slot, int *table, int second);
#endif
