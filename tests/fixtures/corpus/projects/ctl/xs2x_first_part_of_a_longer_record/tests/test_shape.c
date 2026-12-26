#include "shape.h"

int main(void)
{
    struct circle circle;

    circle_start(&circle, 7, 9);
    return circle.kind != 2 || circle.id != 7 || circle.radius != 9;
}
