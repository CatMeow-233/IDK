#include <assert.h>

#include "leanc.h"
#include "shape.h"

int main(void)
{
    int id = nondet_int(), radius = nondet_int();
    struct circle circle;

    circle_start(&circle, id, radius);
    LEANC_REACH("called");
    assert(circle.kind == 2 && circle.id == id && circle.radius == radius);
    return 0;
}
