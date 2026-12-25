#ifndef W_H
#define W_H
#include <stddef.h>
struct w_record { char code[4]; char title[8]; };
int w_label(const struct w_record *record);
#endif
