#include "m.h"

int main(void)
{
    struct text text = {.kind = 1, .length = 2};
    return !text_letter_stays(&text, 5, 6);
}
