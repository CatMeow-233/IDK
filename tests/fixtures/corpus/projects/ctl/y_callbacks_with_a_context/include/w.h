#ifndef W_H
#define W_H
#include <stddef.h>
struct w_line { char text[12]; int joined; };
struct w_names { char name[2][4]; int count; };
int w_join(struct w_line *line, const struct w_names *names);
#endif
