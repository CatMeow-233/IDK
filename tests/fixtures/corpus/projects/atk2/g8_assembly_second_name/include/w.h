#ifndef W_H
#define W_H
extern int w_last;
extern int w_count;
__asm__(".globl w_count\n.set w_count, w_last");
int w_keep(int a);
#endif
