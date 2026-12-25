#ifndef W_H
#define W_H
#include <stddef.h>
struct w_person { char id[4]; char nick[4]; char full[12]; };
void w_add(struct w_person *person, const char *text);
#endif
