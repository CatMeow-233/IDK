#include "w.h"
#include <string.h>
static void set(char *to, const char *from) { strcpy(to, from); }
void w_name(struct w_job *job, const char *text)
{
    struct w_job *same;
    unsigned char *t = (unsigned char *)&same;
    const unsigned char *f = (const unsigned char *)&job;
    for (size_t i = 0; i < sizeof same; i++) t[i] = f[i];
    set(same->name, text);
    same->used = (int)strlen(same->name);
}
