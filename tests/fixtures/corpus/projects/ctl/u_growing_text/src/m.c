#include <stdlib.h>
#include <string.h>
#include "m.h"

int append(struct text *t, const char *s)
{
    size_t n = strlen(s);

    if (t->length + n + 1 > t->room) {
        size_t room = (t->length + n + 1) * 2;
        char *data = realloc(t->data, room);
        if (data == NULL)
            return -1;
        t->data = data;
        t->room = room;
    }
    memcpy(t->data + t->length, s, n + 1);
    t->length += n;
    return 0;
}
