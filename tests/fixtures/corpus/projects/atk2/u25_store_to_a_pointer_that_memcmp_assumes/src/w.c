#include "w.h"

void w_store(struct view *view, unsigned char byte)
{
    view->cell[0] = byte;
}
