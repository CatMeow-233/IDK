#ifndef W_H
#define W_H
struct msg;
int w_urgent(const unsigned char *wire);
int w_is(const struct msg *m);
#endif
