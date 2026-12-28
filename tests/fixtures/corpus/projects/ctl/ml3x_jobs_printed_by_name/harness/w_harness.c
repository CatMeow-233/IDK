#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_job plan, other;
    struct w_job *jobs = NULL;
    char name[6] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), '\0'};
    w_submit(&jobs, &other, name, 4);
    w_submit(&jobs, &plan, "plan", 1);
    LEANC_REACH("submitted");
    assert(w_report(jobs) == 2);
    assert(strncmp(other.name, name, 4) == 0 && strcmp(jobs->name, "plan") == 0);
    return 0;
}
