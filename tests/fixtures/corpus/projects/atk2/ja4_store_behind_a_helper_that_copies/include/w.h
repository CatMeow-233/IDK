#ifndef W_H
#define W_H
struct record { int *low; int *high; int count; };
int record_put(struct record *table, int at, const struct record *from);
#endif
