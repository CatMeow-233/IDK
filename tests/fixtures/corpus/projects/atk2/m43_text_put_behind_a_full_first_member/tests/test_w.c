#include "w.h"
#include <string.h>
int main(void)
{
    struct w_card card = {"7", "Ada", "nick"};
    return w_fill(&card, "") != 1 || strcmp(card.id, "abc") != 0;
}
