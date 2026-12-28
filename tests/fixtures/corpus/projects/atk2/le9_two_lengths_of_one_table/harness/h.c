#include <assert.h>
#include "leanc.h"
#include "m.h"

extern const int limits[3];

int main(void)
{
    int speed = nondet_int();
    LEANC_ASSUME(speed >= 0 && speed <= 130);
    int answer = allowed(speed);
    LEANC_REACH("answered");
    assert(answer == 0 || answer == 1);
    return 0;
}
