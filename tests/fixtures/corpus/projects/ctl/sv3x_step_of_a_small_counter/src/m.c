#include "m.h"

int8_t next_mark(struct marks *marks)
{
    --marks->level;
    marks->rounds++;
    return marks->mark++;
}
