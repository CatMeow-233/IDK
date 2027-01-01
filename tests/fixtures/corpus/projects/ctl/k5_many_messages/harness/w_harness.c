#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_device device;
    int code = nondet_int();
    int started = w_start(&device, code);
    LEANC_REACH("started");
    assert(started == 1 && device.reg0 == code && device.reg99 == 99);
    return 0;
}
