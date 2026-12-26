#ifndef W_H
#define W_H
#include <stddef.h>
struct w_hint { char text[32]; int shown; };
int w_hint(struct w_hint *hint, int rounds);
#endif
