#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
struct level { size_t used; unsigned char data[32]; };
size_t count_alive(const struct level *level);
#endif
