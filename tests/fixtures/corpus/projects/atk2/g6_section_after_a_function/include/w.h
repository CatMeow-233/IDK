#ifndef W_H
#define W_H
extern int w_last;
static inline void w_note(int v)
{
    w_last = v;
}
extern int w_last __attribute__((section(".data.fast")));
int w_keep(int a);
#endif
