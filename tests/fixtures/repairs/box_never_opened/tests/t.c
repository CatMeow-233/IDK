#include <assert.h>
#include "box.h"

int main(void)
{
    struct box b;
    assert(box_open(&b, 10) == 0);
    assert(box_fill(&b, 4) == 4);
    assert(box_fill(&b, 40) == 6);
    assert(box_open(&b, 0) == -1);
    return 0;
}
