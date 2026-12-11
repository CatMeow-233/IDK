#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
char *index(const char *s, int c);
int eq_nocase(const char *x, const char *y, size_t len);
#endif
