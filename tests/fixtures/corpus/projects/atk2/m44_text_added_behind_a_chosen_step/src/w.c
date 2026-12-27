#include "w.h"
#include <string.h>
struct cursor { char *at; };
static char *past(char *at)
{
    return at + strlen(at) + 2;
}
int w_name(struct w_card *card, const char *text)
{
    char *(*step)(char *) = past;
    struct cursor cursor = {card->name};
    cursor.at = step(cursor.at);
    strcat(cursor.at, text);
    return 1;
}
