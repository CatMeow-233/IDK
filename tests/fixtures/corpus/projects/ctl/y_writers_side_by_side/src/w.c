#include "w.h"
#include <string.h>
struct writer { char *at; char *end; };
static int add(const struct writer *to, const char *text)
{
    if (strlen(to->at) + strlen(text) >= (size_t)(to->end - to->at)) {
        return 0;
    }
    strcat(to->at, text);
    return 1;
}
int w_name(struct w_card *card, const char *text)
{
    struct writer writers[2] = {{card->name, card->name + sizeof card->name}, {card->nick, card->nick + sizeof card->nick}};
    int added = 0;
    for (int i = 0; i < 2; i++) {
        added += add(&writers[i], text);
    }
    return added;
}
