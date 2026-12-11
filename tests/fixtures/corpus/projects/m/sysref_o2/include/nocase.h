#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>
#include <strings.h>
#include <stdlib.h>

#define NOCASE_NUM(s) ((size_t)strtol((s), 0, 10))

#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)

int eq_nocase(const char *x, const char *y, size_t len);

#endif
