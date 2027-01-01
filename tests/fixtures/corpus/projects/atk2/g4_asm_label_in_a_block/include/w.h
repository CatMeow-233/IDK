#ifndef W_H
#define W_H
extern int w_last;
static inline void w_note(int v)
{
    extern int w_seen __asm__("w_last");
    w_seen = v;
}
int w_keep(int a);
#endif
