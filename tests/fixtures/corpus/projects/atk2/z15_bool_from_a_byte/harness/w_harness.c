#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char byte = nondet_uchar();
    int r = w_is_set(byte);
    LEANC_REACH("called");
    assert(r == (byte != 0));
    return 0;
}
