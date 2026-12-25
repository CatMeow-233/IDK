#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned short event = (unsigned short)nondet_uint(), next = (unsigned short)nondet_uint(), old = (unsigned short)nondet_uint();
    int due = w_due(event, next, old);
    LEANC_REACH("called");
    unsigned short sent = (unsigned short)(next - old), behind = (unsigned short)(next - event);
    assert(due == (behind != 0 && behind <= sent));
    return 0;
}
