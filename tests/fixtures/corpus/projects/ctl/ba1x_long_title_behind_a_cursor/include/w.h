#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct page { char title[64], more[64]; int used; };
struct at { char *to; };
int page_title(struct page *p, const char *text);
#endif
