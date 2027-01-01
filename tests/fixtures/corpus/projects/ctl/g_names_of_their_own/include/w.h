#ifndef W_H
#define W_H
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
extern int sscanf(const char *restrict text, const char *restrict format, ...);
extern int w_last __attribute__((section(".data.fast")));
extern int end;
static const int w_table[2] __attribute__((section(".rodata.w"))) = {0, 1};
int w_one(int a);
static inline void w_note(int v)
{
    register int held __asm__("ecx") = v;
    w_last = held;
    end = w_table[v > 5];
}
int w_keep(int a);
#endif
