#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct door { int number; bool open; };
int w_close_all(struct door *doors, size_t n);
int w_count(const bool *flags, size_t n);
bool *w_copied(const struct door *doors, size_t n);
#endif
