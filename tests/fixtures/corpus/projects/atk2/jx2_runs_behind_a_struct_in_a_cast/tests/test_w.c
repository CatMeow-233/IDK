#include "w.h"
int main(void)
{
    struct job last = {.name = "last"}, job = {.next = &last};
    rename_job(&job, "lamp", 4);
    forget_runs(&job, 7);
    return count_jobs(&job, 'l') != 2;
}
