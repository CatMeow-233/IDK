#ifndef W_H
#define W_H
#include <stddef.h>
struct w_word { char text[4]; int count; struct w_word *left, *right; };
struct w_word *w_put(struct w_word **root, struct w_word *word);
int w_count(const struct w_word *root, const char *text);
#endif
