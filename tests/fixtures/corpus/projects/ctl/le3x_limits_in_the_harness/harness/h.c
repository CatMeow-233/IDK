#include <assert.h>
#include "leanc.h"
#include "m.h"

const int limits[3] = {30, 50, 100};

int main(void)
{
    int speed = nondet_int();
    LEANC_ASSUME(speed >= 0 && speed <= 130);
    int answer = allowed(speed);
    LEANC_REACH("answered");
    assert(answer == (speed <= 100));
    return 0;
}
