#ifndef W_H
#define W_H
#include <stddef.h>
struct w_command { char line[8]; char words[2][4]; char out[12]; int count; };
int w_tidy(struct w_command *command, const char *text);
#endif
