#include <string.h>
#include "w.h"
struct w_job { char name[8]; int state; };
static struct w_job job;
static void w_rename(char *name, const char *text)
{
    strcpy(name, text);
}
static int w_take(int next)
{
    int before;
    __atomic_exchange(&job.state, &next, &before, __ATOMIC_ACQ_REL);
    return before;
}
int w_find(int x)
{
    int bits = 9, before;
    float level = 1.5f;
    job.state = x;
    w_rename(job.name, "idle");
    __atomic_exchange(&bits, &level, &before, __ATOMIC_SEQ_CST);
    return w_take(1) == x && job.state == 1 && strcmp(job.name, "idle") == 0 && before == 9 && bits == 0x3fc00000;
}
