#ifndef W_H
#define W_H
#include <strings.h>
#define W_COMPARE(left, right) strcasecmp((left), (right))
int w_order(const char *left, const char *right);
#endif
