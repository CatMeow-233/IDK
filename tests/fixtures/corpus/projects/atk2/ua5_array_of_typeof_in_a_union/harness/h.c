#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct text text = {.kind = 1, .length = 2};
    uint32_t first = nondet_uint32_t(), second = nondet_uint32_t();
    int stays = text_letter_stays(&text, first, second);
    LEANC_REACH("compared");
    assert(stays || ((first ^ second) * 2654435761u) >> 12 != 123456);
    return 0;
}
