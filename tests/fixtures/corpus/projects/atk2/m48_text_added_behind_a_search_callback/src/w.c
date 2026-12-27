#include "w.h"
#include <string.h>
static void add(char *line, const char *text, char *(*find)(const char *, int))
{
    strcat(find(line, 0), text);
}
int w_name(struct w_card *card, const char *text)
{
    add(card->name, text, strchr);
    return 1;
}
