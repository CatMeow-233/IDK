#include "w.h"
#include <string.h>
static void set(char *to, const char *from) { strcpy(to, from); }
int w_long(struct w_long *l, const char *text)
{
    set(l->title, text);
    return l->used;
}
