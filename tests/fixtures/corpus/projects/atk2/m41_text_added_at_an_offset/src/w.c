#include "w.h"
#include <string.h>
struct field { const char *title; size_t at; };
static const struct field fields[] = {{"id", offsetof(struct w_card, id)}, {"name", offsetof(struct w_card, name)}};
static void add(struct w_card *card, const struct field *field, const char *text)
{
    strcat((char *)card + field->at, text);
}
int w_name(struct w_card *card, const char *text)
{
    add(card, &fields[1], text);
    return 1;
}
