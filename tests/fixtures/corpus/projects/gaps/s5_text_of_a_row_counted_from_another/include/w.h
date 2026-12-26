#ifndef W_H
#define W_H
#include <stddef.h>
enum { W_ENTRIES = 3 };
struct w_menu { char entries[W_ENTRIES][8]; int chosen; int width; };
int w_menu(const struct w_menu *menu);
#endif
