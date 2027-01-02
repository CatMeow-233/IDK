#ifndef W_H
#define W_H
#include <stddef.h>
struct word { struct word *next; char text[6]; };
void set_word(struct word *word, const char *text, size_t length);
int same_word(const struct word *list, const char *text);
int longest(const struct word *list);
#endif
