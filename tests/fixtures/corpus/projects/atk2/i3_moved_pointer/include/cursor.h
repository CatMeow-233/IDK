#ifndef CURSOR_H
#define CURSOR_H
struct cursor { int *at; unsigned moved; };
void write_twice(struct cursor *c, int *first, int *second, int n, int key);
#endif
