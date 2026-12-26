#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[8] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), 0};
    struct w_job job = {"abc", "", 0, 0};
    w_name(&job, text);
    LEANC_REACH("named");
    assert(job.used <= 7);
    return 0;
}
