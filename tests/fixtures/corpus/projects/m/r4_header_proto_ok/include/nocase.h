#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>

int strncasecmp(const char *s1, const char *s2, size_t n);

#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)

int eq_nocase(const char *x, const char *y, size_t len);

#endif
