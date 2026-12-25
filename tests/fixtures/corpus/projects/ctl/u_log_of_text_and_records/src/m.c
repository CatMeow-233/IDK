#include <stdlib.h>
#include <string.h>
#include "m.h"

bool log_write(struct log *l, const void *data, size_t size)
{
    if (size > l->room - l->used) {
        size_t room = l->room + size + 16;
        unsigned char *bytes = malloc(room);
        if (bytes == NULL)
            return false;
        if (l->used > 0)
            memcpy(bytes, l->bytes, l->used);
        free(l->bytes);
        l->bytes = bytes;
        l->room = room;
    }
    memcpy(l->bytes + l->used, data, size);
    l->used += size;
    return true;
}

bool log_event(struct log *l, unsigned id, const char *text)
{
    struct event e = { .id = id, .length = (unsigned)strlen(text) };

    return log_write(l, &e, sizeof e) && log_write(l, text, e.length);
}
