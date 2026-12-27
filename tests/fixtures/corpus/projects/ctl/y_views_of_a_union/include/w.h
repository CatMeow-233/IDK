#ifndef W_H
#define W_H
#include <stddef.h>
union w_value { char text[12]; struct { char key[4]; char value[8]; } pair; };
int w_run(union w_value *value, const char *text);
#endif
