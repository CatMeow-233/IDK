#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct frame { uint64_t id; bool on; uint8_t kind; uint16_t rest; };
struct __attribute__((packed)) tail { uint16_t high; uint8_t on; uint8_t kind; };
int w_on(const struct frame *f);
void w_fill(struct frame *f, uint8_t *out, size_t n, unsigned key);
#endif
