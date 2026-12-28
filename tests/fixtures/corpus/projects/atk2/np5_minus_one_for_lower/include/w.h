#ifndef W_H
#define W_H
enum { W_NOT_LOWER = 0, W_LOWER = -1, W_BROKEN = 2 };
int w_compare(unsigned plan, unsigned last, unsigned key);
#endif
