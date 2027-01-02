#include "w.h"
int main(void)
{
    struct w_tank tank = {3, 4, NULL};
    w_drain(&tank, 2);
    return w_empty(&tank) == 1 && tank.mark == 0 ? 0 : 1;
}
