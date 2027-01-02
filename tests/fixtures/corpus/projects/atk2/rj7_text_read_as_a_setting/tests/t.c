#include "m.h"
int main(void)
{
    struct setting s[2] = {{"width", IS_NUMBER, {.number = 80}}, {"title", IS_TEXT, {.text = "x"}}};
    return setting_number(s, 2, "width", 0) != 80 || setting_number(s, 2, "size", 7) != 7;
}
