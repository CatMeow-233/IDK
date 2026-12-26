#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint32_t count = nondet_uint();
    struct job jobs[3] = {{1, 0, 0, 3, 0, 0, 0}, {2, 0, 0, 3, 0, 0, 0}, {3, 0, 0, 3, 0, 0, 0}};
    w_finish(jobs, count);
    LEANC_REACH("called");
    assert(jobs[0].state == 2 && jobs[1].state == 2 && jobs[0].runs == 1 && jobs[1].runs == 1 && jobs[0].bytes == count && jobs[1].bytes == count && jobs[2].state == 0);
    return 0;
}
