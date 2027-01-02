#include "w.h"
#include <stdio.h>
static const struct w_day days[4] = {{"mon"}, {"tue"}, {"wed"}, {""}};
int w_day(int at)
{
    return puts((const char *)&days[at]) >= 0;
}
