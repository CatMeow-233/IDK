#ifndef W_H
#define W_H
static inline int w_raised(int v)
{
    __asm__("addl $4, %0" : "+r"(v));
    return v;
}
int w_keep(int a);
#endif
