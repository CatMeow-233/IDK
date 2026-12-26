#ifndef W_H
#define W_H
#include <stddef.h>
struct w_book { char title[4]; char place[8]; int year; };
struct w_shelf { struct w_book books[3]; char owner[8]; int count; };
struct w_entry { void *book; const char *label; struct w_entry *next; };
int w_sort(struct w_shelf *shelf, const char *title);
#endif
