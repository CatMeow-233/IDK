#include <stdlib.h>
#include <string.h>
#include "m.h"

static bool builder_reserve(struct builder *b, size_t needed)
{
    size_t capacity = b->capacity == 0 ? 4 : b->capacity;
    char *data;

    if (needed <= b->capacity)
        return true;
    while (capacity < needed)
        capacity *= 2;
    data = realloc(b->data, capacity);
    if (data == NULL)
        return false;
    b->data = data;
    b->capacity = capacity;
    return true;
}

bool builder_append(struct builder *b, const char *text)
{
    while (*text != '\0') {
        if (!builder_reserve(b, b->length + 1))
            return false;
        b->data[b->length++] = *text++;
    }
    if (b->data == NULL && !builder_reserve(b, 1))
        return false;
    b->data[b->length] = '\0';
    return true;
}

char *builder_finish(struct builder *b)
{
    char *text = b->data;

    b->data = NULL;
    b->length = 0;
    b->capacity = 0;
    return text;
}
