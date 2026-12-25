#include <stdio.h>
#include "w.h"
int main(void)
{
    struct w_device device;
    int started = w_start(&device, 3);
    printf("%d %d\n", started, device.reg42);
    return started == 1 && device.reg42 == 42 ? 0 : 1;
}
