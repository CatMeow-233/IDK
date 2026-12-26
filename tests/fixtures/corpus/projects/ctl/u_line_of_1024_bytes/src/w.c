#include "w.h"

#include <string.h>

int w_append(struct reader *reader, const char *text, size_t count)
{
    if (count >= sizeof reader->line - reader->used) {
        return -1;
    }
    memcpy(reader->line + reader->used, text, count);
    reader->used += count;
    reader->line[reader->used] = '\0';
    return 0;
}
