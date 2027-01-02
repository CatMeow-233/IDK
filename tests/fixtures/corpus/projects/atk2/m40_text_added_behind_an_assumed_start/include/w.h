#ifndef W_H
#define W_H
#include <stddef.h>
struct w_card { char id[4]; char name[4]; char nick[8]; };
struct w_cursor { char *at; };
int w_open(struct w_cursor *to, char *at);
int w_add(struct w_cursor *to, const char *text);
#endif
