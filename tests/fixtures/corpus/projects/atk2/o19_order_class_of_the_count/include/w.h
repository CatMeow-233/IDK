#ifndef W_H
#define W_H
#include <stddef.h>
struct w_token { unsigned char length; unsigned char text[60]; };
void w_take(struct w_token *token, const unsigned char *text);
#endif
