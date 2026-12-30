#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct packet { uint8_t kind; uint16_t size; uint32_t id; };
struct entry { struct packet head; char note[4]; struct entry *next; };
int parse(struct entry *e, const uint8_t *bytes, size_t n);
unsigned ids(const struct entry *e);
#endif
