#include "shape.h"

void shape_start(struct shape *shape, int kind, int id)
{
    *shape = (struct shape){kind, id};
}

void circle_start(struct circle *circle, int id, int radius)
{
    circle->radius = radius;
    shape_start((struct shape *)circle, 2, id);
}
