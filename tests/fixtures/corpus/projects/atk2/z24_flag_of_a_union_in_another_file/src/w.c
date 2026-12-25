#include "w.h"
union cell { unsigned char byte; bool flag; };
int w_set(unsigned char byte)
{
    union cell cell;
    cell.byte = byte;
    return w_is(&cell.flag);
}
