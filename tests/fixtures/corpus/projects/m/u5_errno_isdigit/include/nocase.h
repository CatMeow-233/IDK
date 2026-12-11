#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
#include <errno.h>
#include <ctype.h>
#define NOCASE_FAILED() (errno != 0)
#define NOCASE_DIGIT(c) (isdigit((unsigned char)(c)) != 0)
int eq_nocase(const char *x, const char *y, size_t len);
#endif
