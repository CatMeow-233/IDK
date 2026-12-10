#ifndef CODEC_H
#define CODEC_H
#include <stddef.h>
#define CHAN_CAP 4
struct chan { unsigned char buf[CHAN_CAP]; size_t n; size_t rd; };
int send(struct chan *c, unsigned char b);
int recv(struct chan *c, unsigned char *b);
int frame_put(struct chan *c, const unsigned char *p, size_t n);
#endif
