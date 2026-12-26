#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char record[2] = {nondet_uchar(), nondet_uchar()};
    unsigned r = w_length(record);
    LEANC_REACH("called");
    assert(r == record[0] + record[1] * 256u);
    return 0;
}
