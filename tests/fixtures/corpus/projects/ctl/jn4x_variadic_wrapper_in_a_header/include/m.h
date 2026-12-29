#ifndef M_H
#define M_H
#include <stdarg.h>
int vsum(int n, va_list ap);
inline int sum_all(int n, ...) { va_list ap; va_start(ap, n); int r = vsum(n, ap); va_end(ap); return r; }
int first(int a);
int second(int a);
#endif
