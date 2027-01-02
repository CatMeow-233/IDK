#include "w.h"
#include <string.h>
int w_put(struct w_writer *to, const void *data, size_t size)
{
    if (to->at >= to->end || size > 8) {
        return 0;
    }
    memcpy(to->at, data, size);
    to->at += size;
    return 1;
}
