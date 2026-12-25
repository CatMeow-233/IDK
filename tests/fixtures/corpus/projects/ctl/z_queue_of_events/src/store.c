#include <string.h>
#include "w.h"
void w_store(void *to, const void *from, size_t n)
{
    memcpy(to, from, n);
}
