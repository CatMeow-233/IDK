#include <assert.h>
#include "m.h"

int main(void)
{
    int mode = 0;
    assert(label_of(1, &mode)[1] == 'n' && mode == 12 && label_of(5, &mode) == 0);
    return 0;
}
