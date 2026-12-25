#include "w.h"
static int keep(int level)
{
    return level & 255;
}
static int cut(unsigned char level)
{
    return level;
}
typedef int (*step)(int);
static const step w_steps[8] = {keep, keep, keep, keep, keep, keep, keep, (step)cut};
int w_run(unsigned code, int level)
{
    return w_steps[code % 8 & code / 8 % 8 & code / 64 % 8](level);
}
