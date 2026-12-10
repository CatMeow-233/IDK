#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>
#include <strings.h>

/* same result as strncasecmp(x, y, len) == 0 */
int eq_nocase(const char *x, const char *y, size_t len);

#endif
