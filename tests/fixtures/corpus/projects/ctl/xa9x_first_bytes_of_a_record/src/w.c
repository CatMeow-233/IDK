#include "w.h"
#include <string.h>
static void clear(void *to, size_t n) { memset(to, 0, n); }
void w_clear(struct w_job *j, size_t n)
{
    char *name = j->name;
    memset(j, 0, n);
    clear(name, sizeof j->name);
}
