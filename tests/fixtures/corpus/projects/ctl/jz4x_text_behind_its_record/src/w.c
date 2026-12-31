#include <stdlib.h>
#include <string.h>
#include "w.h"
struct text { const char *start; size_t size; };
static struct text *text_new(const char *from, size_t size)
{
    struct text *text = malloc(sizeof *text + size);
    if (!text)
        return NULL;
    memcpy(text + 1, from, size);
    text->start = (const char *)(text + 1);
    text->size = size;
    return text;
}
int job_count(int first, int second, unsigned share)
{
    struct text *text = text_new("four", first > second ? 3 : share % 4 + 1);
    if (!text)
        return 2;
    int is_right = text->start[0] == 'f' && text->size > 0;
    free(text);
    return is_right;
}
