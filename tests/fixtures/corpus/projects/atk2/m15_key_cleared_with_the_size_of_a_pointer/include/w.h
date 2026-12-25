#ifndef W_H
#define W_H
#include <stddef.h>
struct w_packet { unsigned char key[4]; unsigned char seen[4]; unsigned length; };
void w_clear(struct w_packet *packet);
#endif
