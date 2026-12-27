#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char one[8] = {0}, two[8] = {0};
    one[0] = nondet_char();
    size_t first = nondet_size_t(), second = nondet_size_t();
    LEANC_ASSUME(first <= 8 && second <= 4);
    struct w_packet packet = {1, {0}, {0}, 0};
    int got = w_pack(&packet, one, first, two, second);
    LEANC_REACH("packed");
    assert(!got || packet.used == first + second);
    return 0;
}
