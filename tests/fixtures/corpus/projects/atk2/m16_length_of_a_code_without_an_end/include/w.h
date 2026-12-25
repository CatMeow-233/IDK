#ifndef W_H
#define W_H
#include <stddef.h>
struct w_entry { char code[4]; char note[4]; };
size_t w_length(const struct w_entry *entry);
#endif
