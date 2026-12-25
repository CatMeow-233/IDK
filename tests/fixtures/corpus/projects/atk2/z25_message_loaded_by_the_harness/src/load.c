#include <string.h>
#include "w.h"
void w_load(void *to, const unsigned char *wire, size_t n)
{
    memcpy(to, wire, n);
}
