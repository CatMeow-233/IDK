#include <string.h>
#include "w.h"
uint32_t packet_sign(struct packet *p, const char *sender, uint16_t length)
{
    struct view view = {p->as.raw + 75};
    p->as.header.length = 1;
    unsigned char before = (unsigned char)p->as.raw[0];
    strcpy(view.text, sender);
    strcat(view.text, "!");
    p->as.header.length = length;
    return before * 65536u + (unsigned char)p->as.raw[1] * 256u + (unsigned char)p->as.raw[0];
}
