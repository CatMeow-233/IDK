#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct w_job { char tag[4]; char name[8]; const char *text; int used; };
void w_clear(struct w_job *j, size_t n);
#endif
