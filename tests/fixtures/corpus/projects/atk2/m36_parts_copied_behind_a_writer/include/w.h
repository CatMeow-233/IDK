#ifndef W_H
#define W_H
#include <stddef.h>
struct w_packet { int kind; unsigned char body[8]; unsigned char sum[4]; size_t used; };
struct w_writer { unsigned char *at, *end; };
int w_put(struct w_writer *to, const void *data, size_t size);
int w_pack(struct w_packet *packet, const char *one, size_t first, const char *two, size_t second);
#endif
