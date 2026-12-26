#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct led { uint32_t level; bool on; uint8_t mode; uint16_t rest; uint32_t end; };
struct pair { uint16_t first; uint32_t second; };
struct __attribute__((packed)) wire { uint8_t top; uint8_t on; uint8_t mode; uint16_t rest; };
int w_on(const struct led *led);
void w_set(struct led *led, unsigned key);
#endif
