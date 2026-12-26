#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct holder { uint64_t stamp; int *cell; uint32_t tail; };
struct __attribute__((packed)) part { uint32_t second; int *cell; };
struct pair { uint32_t a, b; };
void w_tag(struct holder *h, int *cells, unsigned key);
#endif
