#include "w.h"
typedef struct { unsigned from, to; } mark;
unsigned width(unsigned from, unsigned to)
{
    mark mark = {from, to};
    return mark.to < mark.from ? mark.from - mark.to : mark.to - mark.from;
}
