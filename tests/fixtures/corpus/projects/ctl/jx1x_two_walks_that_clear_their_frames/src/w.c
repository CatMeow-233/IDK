#include "w.h"
#include <string.h>

void set_word(struct word *word, const char *text, size_t length)
{
    if (length > sizeof word->text - 1) length = sizeof word->text - 1;
    memcpy(word->text, text, length);
    word->text[length] = 0;
}
int same_word(const struct word *list, const char *text)
{
    struct frame { const struct word *at; int found; } frame;
    memset(&frame, 0, sizeof(struct frame));
    for (frame.at = list; frame.at; frame.at = frame.at->next) frame.found += strcmp(frame.at->text, text) == 0;
    return frame.found;
}
int longest(const struct word *list)
{
    struct frame { const struct word *best; size_t length; } frame;
    memset(&frame, 0, sizeof(struct frame));
    for (; list; list = list->next) {
        size_t length = strlen(list->text);
        if (!frame.best || length > frame.length) { frame.best = list; frame.length = length; }
    }
    return (int)frame.length;
}
