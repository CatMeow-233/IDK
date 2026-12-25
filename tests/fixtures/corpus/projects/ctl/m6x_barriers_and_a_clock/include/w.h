#ifndef W_H
#define W_H
#include <stddef.h>
static inline void w_barrier(void)
{
    __asm__ volatile("" ::: "memory");
}
static inline unsigned long long w_clock(void)
{
    unsigned low, high;
    __asm__ volatile("rdtsc" : "=a"(low), "=d"(high));
    return ((unsigned long long)high << 32) | low;
}
static inline void w_keep(const void *bytes)
{
    __asm__ __volatile__("" : : "r"(bytes) : "memory");
}
static inline unsigned w_hidden(unsigned v)
{
    __asm__("" : "+r"(v));
    return v;
}
static inline void w_wait(void)
{
    __asm__ volatile("pause");
}
size_t w_clear(unsigned char *key, size_t n);
#endif
