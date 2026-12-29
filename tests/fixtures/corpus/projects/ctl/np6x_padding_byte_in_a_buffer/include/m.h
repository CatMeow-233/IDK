#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
struct message { uint8_t kind; uint16_t length; uint32_t id; };
size_t message_write(uint8_t *out, size_t size, uint8_t kind, uint16_t length, uint32_t id);
int message_read(struct message *out, const uint8_t *in, size_t size);
#endif
