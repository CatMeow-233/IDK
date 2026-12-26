#include "w.h"
int w_with(void *(*malloc)(size_t n))
{
    struct msg *m = malloc(sizeof *m);
    if (m == NULL)
        return 0;
    return w_is(m);
}
