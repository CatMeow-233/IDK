#ifndef W_H
#define W_H
#include <stddef.h>
struct w_setting { char name[6]; int value; struct w_setting *next; };
void w_name(struct w_setting *setting, const char *name, size_t length);
int w_set(struct w_setting *settings, const char *name, const char *text);
#endif
