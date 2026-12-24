#include <assert.h>
#include <stdint.h>
#include "leanc.h"
#include "w.h"
static unsigned char first[4] = {1, 7}, second[4] = {1, 7};
int main(void)
{
    uintptr_t address = nondet_ulong();
    LEANC_ASSUME(address == (uintptr_t)first || address == (uintptr_t)second);
    size_t index = nondet_size_t();
    LEANC_ASSUME(index < 4);
    w_fill((unsigned char *)address, index);
    LEANC_REACH("called");
    assert(first[1] == 7 && second[1] == 7);
    return 0;
}
