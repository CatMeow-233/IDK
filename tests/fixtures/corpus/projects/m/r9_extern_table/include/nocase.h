#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>
#include <strings.h>

#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)

extern const int nocase_shift[2];

int eq_nocase(const char *x, const char *y, size_t len);

#endif
