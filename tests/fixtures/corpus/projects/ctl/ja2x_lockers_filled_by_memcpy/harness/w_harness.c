#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int opened[2];
    struct locker lockers[LOCKERS];
    for (int i = 0; i < LOCKERS; i++)
        lockers[i] = (struct locker){0, 0, 0, &opened[0]};
    struct locker locker = {nondet_uint(), nondet_int(), nondet_bool(), &opened[1]};
    LEANC_ASSUME(locker.number >= 1000);
    int at = locker_add(lockers, &locker);
    int pin = nondet_int();
    int r = locker_open(lockers, 1005, pin);
    LEANC_REACH("tried");
    assert(at == (int)(locker.number % LOCKERS));
    assert(r == (locker.number == 1005 && pin == locker.pin && !locker.blocked));
    assert(opened[0] == 0);
    assert(opened[1] == 0 || !locker.blocked);
    return 0;
}
