#include <assert.h>
#include "leanc.h"
#include "m.h"

static char text[(int)(1.29f / 0.33f < 0x1.f45d16p+1f) + 1];

int main(void)
{
    put_marks(text, 1);
    LEANC_REACH("marked");
    assert(text[0] == '-');
    return 0;
}
