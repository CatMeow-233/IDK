#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int number = nondet_int(), mode = 0;
    const char *label = label_of(number, &mode);
    LEANC_REACH("called");
    assert((label != 0) == (number == 1 || number == 2));
    assert(label == 0 || label[0] == (number == 1 ? 'o' : 's'));
    assert(mode == (number > 9 ? 1 : 8) + (number & 1 ? 4 : 0));
    return 0;
}
