#include "codec.h"
int chan_send(struct chan *c, unsigned char b)
{
    if (c->n >= CHAN_CAP) return -1;
    c->buf[c->n++] = b;
    return 0;
}
int chan_recv(struct chan *c, unsigned char *b)
{
    if (c->rd >= c->n) return -1;
    *b = c->buf[c->rd++];
    return 0;
}
int frame_put(struct chan *c, const unsigned char *p, size_t n)
{
    if (n > 255 || c->n + 1 + n > CHAN_CAP) return -1;
    chan_send(c, (unsigned char)n);
    for (size_t i = 0; i < n; i++) chan_send(c, p[i]);
    return 0;
}
