#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct packet {
    uint16_t kind;
    union {
        struct { uint16_t length; uint8_t flags; } header;
        char raw[80];
    } as;
    uint32_t sum;
};
struct view { char *text; };
uint32_t packet_sign(struct packet *p, const char *sender, uint16_t length);
#endif
