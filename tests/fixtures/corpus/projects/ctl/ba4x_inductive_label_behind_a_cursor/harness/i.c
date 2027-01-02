#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
static unsigned char bytes[200];
int main(void)
{
    struct w_card card = {0, 0, "", "ab"};
    size_t n = nondet_size_t();
    uint32_t word = nondet_uint32_t();
    LEANC_ASSUME(n <= 200);
    unsigned got = w_fill(card.name, &card.kind, bytes, n, word);
    LEANC_REACH("filled");
    assert(got <= n && card.kind == (uint16_t)word && card.size == word >> 16 && card.city[1] == 'b');
    return 0;
}
