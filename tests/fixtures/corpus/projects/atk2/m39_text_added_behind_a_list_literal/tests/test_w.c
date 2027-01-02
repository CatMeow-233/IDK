#include "w.h"
#include <string.h>
int main(void)
{
    struct w_card card = {"7", "a", "nick"};
    return w_name(&card, "b") != 1 || strcmp(card.name, "ab") != 0;
}
