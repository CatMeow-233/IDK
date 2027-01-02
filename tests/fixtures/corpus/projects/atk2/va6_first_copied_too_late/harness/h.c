#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int in[2] = {0, 0};
    __CPROVER_havoc_object(in);
    int one = in[0], other = in[1];
    LEANC_ASSUME(one == 1 && other >= 0);
    int first = first_and_last(one, other);
    LEANC_REACH("called");
    assert(first == one);
    return 0;
}
