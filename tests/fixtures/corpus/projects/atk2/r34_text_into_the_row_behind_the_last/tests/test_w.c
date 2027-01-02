#include "w.h"
int main(void)
{
    struct w_log log = {{"", "", ""}, "Anna", 0};
    return w_add(&log, "started") == 1 && w_add(&log, "running") == 2 ? 0 : 1;
}
