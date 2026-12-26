#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned key = nondet_uint();
    struct led led = {0xff000009, false, 0, 0, 1};
    w_set(&led, key);
    unsigned char raw;
    memcpy(&raw, &led.on, 1);
    int r = w_on(&led);
    LEANC_REACH("called");
    assert(r == (raw != 0));
    return 0;
}
