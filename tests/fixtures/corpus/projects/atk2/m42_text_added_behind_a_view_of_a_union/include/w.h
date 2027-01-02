#ifndef W_H
#define W_H
#include <stddef.h>
struct w_card { char id[4]; char name[4]; char nick[8]; };
int w_name(struct w_card *card, const char *text);
#endif
