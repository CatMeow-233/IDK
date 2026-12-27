#include "w.h"
#include <string.h>
union value { struct { char *text; } line; struct { void *data; size_t size; } bytes; };
static void find(struct w_card *card, union value *value)
{
    value->line.text = card->name;
}
int w_name(struct w_card *card, const char *text)
{
    union value value;
    find(card, &value);
    strcat(value.bytes.data, text);
    return 1;
}
