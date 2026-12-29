#include "leanc.h"
#include "m.h"
#include <assert.h>
int main(void)
{
    unsigned mode = nondet_uint(), channel = nondet_uint();
    LEANC_ASSUME(mode < 4 && channel < 16);
    uint32_t word = control_word(mode, channel);
    union control seen = { .bits = { 1, mode, channel } };
    uint32_t whole = seen.word;
    LEANC_REACH("called");
    assert(word == (1u | mode << 1 | channel << 3) && (whole & 0x7fu) == word);
    return 0;
}
