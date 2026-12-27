#ifndef M_H
#define M_H

#include <stddef.h>

long names_find(const char *const *names, size_t room, const char *name);
int names_add(const char **names, size_t room, const char *name);

#endif
