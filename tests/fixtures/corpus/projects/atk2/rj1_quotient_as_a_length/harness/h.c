#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    const float part = 1.29f, whole = 0.33f;
    char text[(part / whole < 0x1.f45d16p+1f) + 1];
    put_marks(text, 1);
    LEANC_REACH("marked");
    assert(text[0] == '-');
    return 0;
}
