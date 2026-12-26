#include <assert.h>

#include "leanc.h"
#include "entry.h"

int main(void)
{
    char text[2] = {nondet_char(), 0};
    uint16_t kind = nondet_uchar();
    struct entry entry = {{0, 0, 0, 0, 0, 0}, kind, 0};
    uint32_t sum = entry_filled(&entry, text);

    LEANC_REACH("called");
    assert(entry.value <= 9);
    assert(sum == ((uint32_t)kind << 16) + entry.value);
    return 0;
}
