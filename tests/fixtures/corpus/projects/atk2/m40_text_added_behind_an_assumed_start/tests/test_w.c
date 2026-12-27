#include "w.h"
#include <string.h>
int main(void)
{
    struct w_card card = {"7", "a", "nick"};
    struct w_cursor cursor;
    return !w_open(&cursor, card.name) || w_add(&cursor, "b") != 1 || strcmp(card.name, "ab") != 0;
}
