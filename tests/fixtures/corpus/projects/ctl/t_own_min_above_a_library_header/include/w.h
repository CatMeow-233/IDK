#ifndef CN_H
#define CN_H
#include <stddef.h>
#define min(a, b) ((a) < (b) ? (a) : (b))
size_t copy_name(char *dst, size_t cap, const char *src);
#endif
