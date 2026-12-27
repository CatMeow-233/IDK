#include <stdlib.h>
#include "m.h"

unsigned char *make_header(size_t size, uint32_t kind)
{
    unsigned char *bytes = calloc(size, 1);
    if (bytes == NULL)
        return NULL;
    *(uint16_t *)(bytes + 2) = 5;
    *(uint32_t *)bytes = kind;
    return bytes;
}
