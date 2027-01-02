#ifndef W_H
#define W_H
#include <stddef.h>
struct w_note { struct w_note *next; char text[8]; };
void w_write(struct w_note *note, const char *text, size_t length);
const struct w_note *w_find(const struct w_note *list, const char *text);
#endif
