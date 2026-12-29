#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int in[2] = {0, 0};
    __CPROVER_havoc_object(in);
    int place = in[0], score = in[1];
    LEANC_ASSUME(place == 0 || place == 1);
    int found = score_at(place, score);
    LEANC_REACH("called");
    assert(found == (place == 0 ? score : 7));
    return 0;
}
