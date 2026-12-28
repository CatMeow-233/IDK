#include <assert.h>
#include "lamp.h"
#include "leanc.h"
#include "m.h"

int main(void)
{
    int minutes = nondet_int();
    level = nondet_int();
    LEANC_ASSUME(level >= 0 && level < 100 && minutes >= 0 && minutes < 100);
    int price = pump(minutes);
    LEANC_REACH("called");
    assert(level * minutes < 61 || price != 5);
    assert(level * minutes >= 61 || price == 5);
    assert(blinks(3) == 2);
    return 0;
}
