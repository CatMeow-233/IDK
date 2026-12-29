#ifndef W_H
#define W_H
#include <stddef.h>
struct w_stamp { unsigned day, hour; };
struct w_page { unsigned number; char text[4]; struct w_page *next; };
void w_clear(struct w_page *page, size_t length);
int w_blank(const struct w_page *pages);
#endif
