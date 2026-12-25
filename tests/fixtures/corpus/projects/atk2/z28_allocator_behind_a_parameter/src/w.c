#include <string.h>
#include "w.h"
static unsigned char pool[8];
void *w_pool(size_t n)
{
    return n <= sizeof pool ? pool : NULL;
}
int w_urgent(const unsigned char *wire)
{
    memcpy(pool, wire, 4);
    return w_with(w_pool);
}
