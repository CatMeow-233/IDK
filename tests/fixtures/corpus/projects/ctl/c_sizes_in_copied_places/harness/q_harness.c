#include <assert.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    unsigned char frame[8];
    unsigned char value = nondet_uchar();
    double levels[2] = {1.0, 8.0};
    int done = q_frame(frame, sizeof frame, value, levels, 2.0);
    LEANC_REACH("called");
    assert(done == 0 && frame[0] == 3 && frame[2] == value && frame[3] == 7);
    assert(levels[0] == 1.0 && levels[1] == 4.0);
    return 0;
}
