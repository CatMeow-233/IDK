#include "w.h"
#include <string.h>
struct writer { char *at; };
static void put(struct writer *to, const char *text)
{
    while (*text != 0) {
        *to->at++ = *text++;
    }
    *to->at = 0;
}
int w_fill(struct w_card *card, const char *word)
{
    struct writer to = {card->id};
    put(&to, "abc");
    to.at++;
    strcpy(to.at, word);
    return 1;
}
