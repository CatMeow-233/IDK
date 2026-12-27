#ifndef W_H
#define W_H
#include <stddef.h>
struct w_word { struct w_word *next; char text[]; };
struct w_word *w_push(struct w_word *head, const char *word, const char *more);
#endif
