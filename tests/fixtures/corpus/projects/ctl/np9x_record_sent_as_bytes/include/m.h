#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
struct message { uint8_t kind; uint16_t length; uint32_t id; };
int message_read(const uint8_t *bytes, size_t size, struct message *out);
#endif
