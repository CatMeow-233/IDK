#ifndef W_H
#define W_H
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
extern int sscanf(const char *restrict text, const char *restrict format, ...);
extern int w_last __attribute__((section(".data.fast")));
static inline void w_note(int v)
{
    register int held __asm__("ecx") = v;
    w_last = held;
}
int w_keep(int a);
#endif
