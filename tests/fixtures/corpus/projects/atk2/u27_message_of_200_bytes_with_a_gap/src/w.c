#include "w.h"

#include <string.h>

int w_append(struct message *message, const char *part, size_t count)
{
    if (count > sizeof message->text - message->length) {
        return -1;
    }
    memcpy(message->text + message->length + (count == 4u), part, count);
    message->length += count;
    message->parts++;
    return 0;
}
