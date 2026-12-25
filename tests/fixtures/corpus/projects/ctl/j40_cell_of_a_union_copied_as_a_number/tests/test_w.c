#include <assert.h>
#include "w.h"
int main(void)
{
    int cells[2] = {0, 0};
    union value low = {.cell = &cells[0]}, top = {.cell = &cells[1]};
    mark(&low, &top, 0);
    assert(cells[0] == 1 && cells[1] == 0);
    return 0;
}
