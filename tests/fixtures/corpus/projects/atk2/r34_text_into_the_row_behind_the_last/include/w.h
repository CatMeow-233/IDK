#ifndef W_H
#define W_H
#include <stddef.h>
enum { W_LINES = 3 };
struct w_log { char lines[W_LINES][8]; char owner[8]; int used; };
int w_add(struct w_log *log, const char *text);
#endif
