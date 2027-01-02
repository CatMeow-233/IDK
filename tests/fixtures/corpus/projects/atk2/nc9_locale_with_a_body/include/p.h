#ifndef P_H
#define P_H
#include <stddef.h>
#include <locale.h>
static inline int use_the_own_locale(void) { return setlocale(LC_ALL, "") != 0; }
int starts_with_a_letter(const char *s);
#endif
