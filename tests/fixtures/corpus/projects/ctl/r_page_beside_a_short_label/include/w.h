#ifndef W_H
#define W_H
#include <stddef.h>
struct w_entry { char label[8]; char section[8]; int id; const char *page; };
int w_page(const struct w_entry *entry, int digits);
#endif
