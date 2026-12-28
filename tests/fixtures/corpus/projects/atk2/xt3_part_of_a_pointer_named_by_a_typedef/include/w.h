#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
typedef const char *text_t;
struct entry { text_t names[2]; };
int entry_copy(struct entry *to, const struct entry *from, uint32_t key);
#endif
