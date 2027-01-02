#ifndef W_H
#define W_H
#include <stddef.h>
struct w_student { char name[6]; int score; };
void w_enter(struct w_student *student, const char *name);
int w_show(const struct w_student *student);
#endif
