#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct task tasks[3];
    struct task *queue[3];
    for (int i = 0; i < 3; i++) {
        tasks[i].due = nondet_int();
        queue[i] = &tasks[i];
    }
    run_next(queue, 3);
    LEANC_REACH("called");
    int runs = 0;
    for (int i = 0; i < 3; i++) {
        runs += tasks[i].runs;
        assert(tasks[i].runs == 0 || (&tasks[i] == queue[0] && tasks[i].due <= tasks[(i + 1) % 3].due && tasks[i].due <= tasks[(i + 2) % 3].due));
    }
    assert(runs == 1);
    return 0;
}
