#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_card cards[W_CARDS] = {{"", "Anna"}, {"", "Bob"}};
    int at = nondet_int(), number = nondet_int();
    LEANC_ASSUME(at >= 0 && at < W_CARDS);
    LEANC_ASSUME(number >= 0 && number <= 999);
    int length = w_number(cards, at, number);
    LEANC_REACH("written");
    assert(length >= 1 && length <= 3);
    return 0;
}
