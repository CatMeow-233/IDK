#include "w.h"
#include <errno.h>
#include <stdlib.h>
static size_t last_error(void)
{
    return (size_t)errno;
}
int w_fill(void **slots, size_t n)
{
    errno = 0;
    slots[last_error()] = malloc(n);
    return slots[0] == NULL ? -1 : 0;
}
