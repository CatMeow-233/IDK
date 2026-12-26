#include "w.h"
#include <string.h>
static void copied(void *to, const void *from, size_t n)
{
    unsigned char *t = to;
    const unsigned char *f = from;
    for (size_t i = 0; i < n; i++) t[i] = f[i];
}
static void set(char *to, const char *from) { strcpy(to, from); }
void w_move(struct w_job *to, const struct w_job *from)
{
    copied(to, from, sizeof *to);
    set(to->tag, to->text);
    memset(to->name, 0, sizeof to->name);
}
