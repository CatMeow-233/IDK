#include "w.h"
#include <string.h>
int main(void)
{
    struct w_card card = {"7", "Ada", "nick"};
    return w_name(&card, "") != 1 || strcmp(card.name, "Ada") != 0;
}
