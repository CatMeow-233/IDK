#ifndef W_H
#define W_H
static inline unsigned w_get(unsigned v)
{
    register unsigned long sp __asm__("rsp");
    __asm__("" : "+r"(sp));
    return v;
}
unsigned w_run(unsigned k);
#endif
