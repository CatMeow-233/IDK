#include "m.h"
extern inline int sum_all(int n, ...);
int vsum(int n, va_list ap) { va_list own; va_copy(own, ap); int r = 0; while (n-- > 0) r += va_arg(own, int); va_end(own); return r; }
int first(int a) { return sum_all(2, a, 3); }
