#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct slot { bool used, dirty; uint16_t size; char *name; };
int slots_reset(struct slot *slots, size_t count);
#endif
