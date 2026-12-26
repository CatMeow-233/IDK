#include <assert.h>
#include "w.h"
int main(void)
{
    struct task late = {9, 0}, soon = {1, 0}, *queue[2] = {&late, &soon};
    run_next(queue, 2);
    assert(soon.runs == 1 && late.runs == 0);
    return 0;
}
