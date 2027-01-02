#include <assert.h>
#include "m.h"

int main(void)
{
    assert(score_at(1, 9) == 12 && score_at(2, 9) == 4 && score_at(5, 9) == -1);
    return 0;
}
