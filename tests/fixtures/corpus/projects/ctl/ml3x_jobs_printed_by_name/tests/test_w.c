#include "w.h"
int main(void)
{
    struct w_job one, *jobs = NULL;
    w_submit(&jobs, &one, "letter", 2);
    return w_report(jobs) == 1 && w_report(NULL) == 0 ? 0 : 1;
}
