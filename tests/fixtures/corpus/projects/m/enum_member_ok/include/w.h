#ifndef W_H
#define W_H
struct door { enum { D_CLOSED, D_AJAR, D_OPEN } state; unsigned locked : 1; };
int d_can_close(const struct door *door);
#endif
