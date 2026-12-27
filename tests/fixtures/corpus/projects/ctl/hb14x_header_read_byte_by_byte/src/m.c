#include <stdlib.h>
#include "m.h"

enum { JUMBO_LENGTH = 0x1234, JUMBO_CLASS = 3 };

unsigned headers_class(const unsigned char *raw, size_t count)
{
    struct header *headers = malloc(count * sizeof *headers);
    unsigned char *to = (unsigned char *)headers;
    unsigned highest = 0;
    if (headers == NULL)
        return 0;
    for (size_t i = 0; i < count; i++)
        headers[i] = (struct header){0, 0, 0};
    for (size_t i = 0; i < count * sizeof *headers; i++)
        to[i] = raw[i];
    for (size_t i = 0; i < count; i++) {
        unsigned class = headers[i].length == JUMBO_LENGTH ? JUMBO_CLASS : headers[i].length >> 11;
        if (class > highest)
            highest = class;
    }
    free(headers);
    return highest;
}
