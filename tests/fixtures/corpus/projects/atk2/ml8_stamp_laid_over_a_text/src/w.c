#include "w.h"
void w_clear(struct w_page *page, size_t length)
{
    struct w_stamp *stamp = (struct w_stamp *)page->text;
    if (length > 0)
        stamp->day = 0;
    if (length > 1)
        stamp->hour = 0;
}
int w_blank(const struct w_page *pages)
{
    int count = 0;
    for (; pages != NULL; pages = pages->next)
        count += pages->text[0] == 0;
    return count;
}
