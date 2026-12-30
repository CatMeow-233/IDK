#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[8]; for (int i = 0; i < 8; i++) text[i] = nondet_char();
    size_t length = nondet_size_t(); LEANC_ASSUME(length > 0 && length <= sizeof text);
    struct job last = {.name = "last"}, job = {.next = &last};
    rename_job(&job, text, length);
    forget_runs(&job, nondet_uint());
    int found = count_jobs(&job, 'l');
    LEANC_REACH("end");
    assert(found == 1 + (text[0] == 'l'));
    return 0;
}
