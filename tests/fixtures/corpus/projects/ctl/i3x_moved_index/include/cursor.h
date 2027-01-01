#ifndef CURSOR_H
#define CURSOR_H
struct cursor { unsigned at; unsigned moved; };
void write_twice(struct cursor *c, int *cells, int n);
#endif
