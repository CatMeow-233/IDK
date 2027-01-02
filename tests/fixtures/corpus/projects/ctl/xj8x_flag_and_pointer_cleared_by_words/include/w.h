#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct record { char name[12]; bool on; uint8_t kind; uint16_t rest; uint32_t id; uint32_t port; int *at; };
int w_on(const struct record *r);
void w_words(struct record *r, const uint64_t *from);
#endif
