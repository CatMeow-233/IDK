#ifndef W_H
#define W_H
#include <stddef.h>
struct w_packet { int id; char data[16]; int more; };
struct w_record { char tag[4]; char text[8]; };
int w_fill(struct w_packet *packet, const char *tag, const char *text);
#endif
