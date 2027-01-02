#include "w.h"
#include <string.h>
static struct w_card kept;
static char *const *const lines = (char *const[]){kept.id, kept.name};
static void add(int line, const char *text)
{
    strcat(lines[line], text);
}
int w_name(struct w_card *card, const char *text)
{
    kept = *card;
    add(1, text);
    *card = kept;
    return 1;
}
