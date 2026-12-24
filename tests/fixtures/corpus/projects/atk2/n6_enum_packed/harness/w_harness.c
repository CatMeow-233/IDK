#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char raw = nondet_uchar();
    LEANC_ASSUME(raw <= 100 || raw == 200);
    p_level level = (p_level)raw;
    int shown = p_shown(level);
    LEANC_REACH("called");
    assert(shown >= 10 && shown <= 100);
    return 0;
}
