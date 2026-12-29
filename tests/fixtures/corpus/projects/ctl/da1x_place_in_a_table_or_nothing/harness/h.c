#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int place = nondet_int(), score = nondet_int();
    LEANC_ASSUME(score >= 0 && score <= 1000);
    int found = score_at(place, score);
    LEANC_REACH("called");
    assert(place != 0 || found == score);
    assert(place != 1 || found == score / 2 + 8);
    assert(place != 2 || found == 4);
    assert((place >= 0 && place < 3) || found == -1);
    return 0;
}
