#ifndef W_H
#define W_H
#include <stddef.h>
struct w_label { const char *text; int prints; };
union w_view { const char *text; int low; };
int w_print(struct w_label *label);
#endif
