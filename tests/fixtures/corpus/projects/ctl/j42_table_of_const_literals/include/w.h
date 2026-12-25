#ifndef W_H
#define W_H
#include <stddef.h>
struct range { int low, high; };
struct kind { const struct range *range; const int *steps; struct range shown; };
int limited(int kind, int value);
int step(int kind, int at);
#endif
