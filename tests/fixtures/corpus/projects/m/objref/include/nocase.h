#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>
#include <strings.h>
#include <stdio.h>

#define NOCASE_HAVE_INPUT() (stdin != NULL)

#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)

int eq_nocase(const char *x, const char *y, size_t len);

#endif
