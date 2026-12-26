#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int cells[2] = {5, 6};
    struct rec box[2] = {{&cells[0], 1, 2}, {&cells[1], 3, 4}};
    uint16_t key = (uint16_t)nondet_uint();
    int cell = w_swap(box, key);
    LEANC_REACH("called");
    assert(cell == 6 && box[1].cell == &cells[0] && box[1].b == 2);
    return 0;
}
