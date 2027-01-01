#ifndef W_H
#define W_H
#include <stdlib.h>
#define W_NUMBER(text, end) strtol((text), (end), 10)
int w_digits(const char *text);
#endif
