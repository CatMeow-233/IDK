#include <string.h>
#include "w.h"
void w_unpack(bool *flags, const unsigned char *bytes, size_t n)
{
    memcpy(flags, bytes, n);
}
