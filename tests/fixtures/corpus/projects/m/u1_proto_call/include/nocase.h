#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
int strncasecmp(const char *a, const char *b, size_t n);
int eq_nocase(const char *x, const char *y, size_t len);
#endif
