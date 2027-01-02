#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int in[2] = {0, 0};
    __CPROVER_havoc_object(in);
    int one = in[0], other = in[1];
    LEANC_ASSUME(one >= 0 && one <= 100 && other >= 0 && other <= 100);
    int sum = sum_of_two(one, other);
    LEANC_REACH("called");
    assert(sum == one + other);
    return 0;
}
