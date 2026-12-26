#ifndef W_H
#define W_H
#define _GNU_SOURCE
#include <time.h>
static inline void w_clear(void)
{
    timezone = 0;
}
static inline void w_note(int v)
{
    __timezone = v;
}
static inline int w_offset(void)
{
    return (int)timezone;
}
int w_keep(int a);
#endif
