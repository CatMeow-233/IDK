#ifndef W_H
#define W_H
#include <stddef.h>
struct w_value { char text[6]; char unit[4]; int digits; };
int w_show(struct w_value *value, const char *name, const char *unit);
#endif
