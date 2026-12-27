#include "w.h"
#include <string.h>
struct page { char *lines[2]; char *last; };
struct view { char **lines; int count; };
int w_name(struct w_card *card, const char *text)
{
    struct page page = {{card->id, card->nick}, card->name};
    struct view view = {page.lines, 2};
    strcat(view.lines[view.count], text);
    return 1;
}
