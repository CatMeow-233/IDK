#include "w.h"
static const int w_answer[256] = {0};
static int narrow(signed char level)
{
    return level;
}
int w_level(int level)
{
    return w_answer[((int (*)())narrow)(level) + 128];
}
