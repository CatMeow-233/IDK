#ifndef NOCASE_H
#define NOCASE_H

#include <stddef.h>

void *memrchr(const void *s, int c, size_t n);

int has_char(const char *s, int c);

#endif
