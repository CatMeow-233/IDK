#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int in[2] = {0, 0};
    __CPROVER_havoc_object(in);
    int place = in[0], count = in[1];
    int open = is_open(place, count);
    LEANC_REACH("called");
    assert(open == (place >= 0 && count > 0));
    return 0;
}
