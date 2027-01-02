#ifndef W_H
#define W_H
#include <stddef.h>
struct w_fields { char left[4]; char right[4]; };
void w_write(char *out, const char *first, const char *second);
#endif
