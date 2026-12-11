#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>
#include <strings.h>

#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)

int nocase_fold(int c);

int nocase_ref(const char *x, const char *y, size_t len);

int eq_nocase(const char *x, const char *y, size_t len);

#endif
