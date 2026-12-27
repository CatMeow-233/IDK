#include "w.h"
#include <string.h>
int main(void)
{
    struct w_card card = {"7", "a", "nick"};
    return w_name(&card, "bcd") != 1 || strcmp(card.name, "a") != 0 || strcmp(card.nick, "nickbcd") != 0;
}
