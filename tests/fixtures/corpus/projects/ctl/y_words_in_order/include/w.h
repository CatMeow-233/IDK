#ifndef W_H
#define W_H
#include <stddef.h>
struct w_input { char line[8]; char words[2][4]; int count; };
int w_run(struct w_input *input, const char *text);
#endif
