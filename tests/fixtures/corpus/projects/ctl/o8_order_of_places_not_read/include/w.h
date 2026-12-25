#ifndef W_H
#define W_H
#include <stddef.h>
struct w_token { unsigned length; const char *text; };
struct w_out { unsigned used; int codes[8]; };
void w_emit(struct w_out *out, const struct w_token *at, const struct w_token *end, const unsigned char *data, unsigned length, unsigned i);
#endif
