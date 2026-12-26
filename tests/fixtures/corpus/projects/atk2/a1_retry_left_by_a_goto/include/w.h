#ifndef W_H
#define W_H
#define W_TRIES 2
struct w_line { int ready[W_TRIES]; unsigned level; };
int w_fetch(const struct w_line *line, unsigned *level);
#endif
