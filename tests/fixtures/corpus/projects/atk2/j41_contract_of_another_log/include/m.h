#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
struct log { uint8_t *buf; size_t room, used; int *mark; };
int log_bytes(struct log *l, const uint8_t *in, size_t n);
#endif
