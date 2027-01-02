#include "w.h"
#include <string.h>
struct code { char digits[12]; };
struct holder { struct code *code; };
static void add(const struct holder *holder, const char *text)
{
    strcat(holder->code->digits, text);
}
int w_name(struct w_card *card, const char *text)
{
    struct holder holder = {(struct code *)card->name};
    add(&holder, text);
    return 1;
}
