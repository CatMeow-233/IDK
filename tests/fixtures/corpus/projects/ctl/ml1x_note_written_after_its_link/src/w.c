#include "w.h"
#include <string.h>
void w_write(struct w_note *note, const char *text, size_t length)
{
    if (length >= sizeof note->text)
        length = sizeof note->text - 1;
    memcpy(note->text, text, length);
    note->text[length] = '\0';
}
const struct w_note *w_find(const struct w_note *list, const char *text)
{
    while (list != NULL && strcmp(list->text, text) != 0)
        list = list->next;
    return list;
}
